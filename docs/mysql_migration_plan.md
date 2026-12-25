# TOPO 系统数据库问题总结与 MySQL 迁移方案

> 适用版本：v1.8.0（2026-12）｜当前数据库：`backend/instance/topo_system.db`（SQLite，约 16 MB，102 张表）

## 一、现状盘点

| 项目 | 现状 |
|---|---|
| 数据库引擎 | SQLite 3（文件库），`SQLALCHEMY_DATABASE_URI` 支持 `DATABASE_URL` 覆盖 |
| 规模 | 102 张表；`attendance_records` 6601 行、`rd_kanban_comments` 1691 行、`wiki_pages` 1010 行、`activities` 734 行、`audit_logs` 435 行、`rd_kanban_items` 197 行 |
| 已做优化 | WAL 模式、`busy_timeout=30s`、`PRAGMA foreign_keys=ON`、`check_same_thread=False`、`pool_pre_ping` |
| 写入方 | Flask 后端（5000 端口，当前存在两个 python 进程同时监听）+ 外部同步脚本（如 `sync_wekan_to_kanban.py`）直连 `sqlite3` 写库 |
| 现有配置线索 | 根目录 `.env.mysql` 已有 MySQL 连接样例；`backend/requirements.txt` 已注释 `PyMySQL` / `mysql-connector-python`；虚拟环境已安装 `PyMySQL 1.4.6` |

## 二、SQLite 问题总结

| # | 问题 | 在本项目中的具体表现 | 影响 |
|---|---|---|---|
| 1 | **写写并发互斥** | SQLite 同一时刻只允许一个写事务；WAL 只解决读写不互斥。审计日志、活动记录、通知、WebSocket、WeKan 同步脚本、批量导入都要写库，且当前 5000 端口有重复后端进程 | 高峰期或同步期间出现 `database is locked`，请求 500 / 数据写入丢失 |
| 2 | **无法多实例 / 多机部署** | 依赖同一台机器的本地文件锁，网络文件系统（NFS/SMB）下锁不可靠 | 不能做负载均衡、双机热备、容器多副本，只能单机垂直扩容 |
| 3 | **无网络访问与权限体系** | 只能通过 OS 文件权限控制，不能按账号/库/表授权与审计 | 无法做 DBA 分工、最小权限、独立只读报表账号 |
| 4 | **备份与容灾弱** | WAL 模式下直接 `cp` 文件可能漏掉未检查点的 `-wal` 内容；无主从复制、binlog、时点恢复 | 备份可能不一致；故障只能恢复到最近一次文件备份，RPO 差 |
| 5 | **复杂查询能力有限** | 无并行查询、无物化视图；`tags` 等结构只能以 JSON 字符串存储后解析；统计报表、全文搜索、物料 ABC 分析依赖全表扫描 | 数据量增至几十万/百万行后聚合、检索明显变慢 |
| 6 | **DDL 能力受限** | 不支持便捷改列类型/删列/加约束；项目里已积累近 20 个 `PRAGMA table_info` 手写补丁迁移脚本（含 `run_app.py` 启动时的列检查） | 102 张表后续演进维护成本高 |
| 7 | **单文件损坏风险** | 磁盘写满或文件损坏影响整库；无页级/表级隔离 | 故障放大为全系统不可用 |

**判断**：当前单机小数据量下 SQLite 仍可运行，但一旦并发写入增加、需要双机或规范备份，就会成为瓶颈。迁移到 MySQL 8.0 是低风险、高收益的选择。

## 三、目标架构与选型

- **目标数据库**：MySQL 8.0（InnoDB），字符集 `utf8mb4` / `utf8mb4_0900_ai_ci`，时区 `+08:00`
- **选型理由**：项目已有 `.env.mysql` 与依赖注释；PyMySQL 驱动已在虚拟环境可用；SQLAlchemy 2.0 对 MySQL 8 支持成熟；运维与恢复工具链（`mysqldump` + binlog）完善
- **驱动**：`PyMySQL==1.4.6`（与当前 `.venv` 一致），连接串 `mysql+pymysql://user:password@host:3306/topo_system?charset=utf8mb4`
- **兼容边界**：SQLAlchemy 模型层基本无需改动（未发现无长度 `String` 或被索引的 `Text`），主要改动集中在**方言相关 SQL 与启动配置**

## 四、代码改造清单（按文件）

### 1. `backend/enhanced_app.py`（核心）

| 行号 | 现状 | 改造 |
|---|---|---|
| 77 | `SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL', sqlite:///...)` | 保留；通过环境变量切换即可，无需改代码 |
| 80-87 | `connect_args: {timeout: 30, check_same_thread: False}` 无条件注入 | **必须按方言条件化**，否则 MySQL 引擎初始化报 `Invalid argument(s) 'timeout','check_same_thread'`；MySQL 分支改用 `pool_size=10, max_overflow=20, pool_timeout=30, pool_recycle=1800, pool_pre_ping=True` |
| 95-103 | 连接事件执行 `PRAGMA foreign_keys=ON` | 仅当 `dbapi_connection.__class__.__module__` 含 `sqlite3` 时执行（MySQL InnoDB 默认强制外键） |
| 4593 / 4626 / 4677 | 种子数据使用 `datetime('now')`（SQLite UTC） | 改为 `NOW()` 或由 Python 传入北京时间 `datetime.now()`；注意保持「数据库存北京时间 naive」的既有口径，MySQL 连接需设 `time_zone='+08:00'` |
| 4721-4732 | `PRAGMA journal_mode=WAL` / `busy_timeout` / `wal_autocheckpoint`、`db.create_all()` | PRAGMA 仅 SQLite 执行；MySQL 下用 `CREATE DATABASE IF NOT EXISTS` + `db.create_all()` |

### 2. API 与启动脚本中的方言 SQL

| 文件:行号 | 现状 | 改造 |
|---|---|---|
| `backend/api/rd_kanban.py:647` | `PRAGMA table_info(rd_kanban_items)` | 改用 SQLAlchemy `inspect(db.engine).get_columns('rd_kanban_items')`，跨方言通用 |
| `backend/api/rd_kanban.py:543,575,594,618` | `Column(Integer, primary_key=True, autoincrement=True)` | SQLAlchemy 会映射为 MySQL `AUTO_INCREMENT`，保留即可；导入时显式写 `id` 以维持原有关联 |
| `backend/api/performance.py:284-304` | `import sqlite3` + `VACUUM`；`SELECT name FROM sqlite_master` | VACUUM → `OPTIMIZE TABLE`；索引查询 → `information_schema.STATISTICS` |
| `backend/api/system.py:361,369` | `SELECT name FROM sqlite_master`；`SELECT COUNT(*) FROM "{table}"` | → `information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()`；标识符用反引号或 `db.dialect.identifier_preparer.quote()` |
| `backend/run_app.py:35+` | 直接 `sqlite3.connect(db_path)` + `PRAGMA table_info` 做启动列检查 | 改为 SQLAlchemy `inspect()`，并仅在 SQLite 方言下执行（MySQL 表结构由迁移脚本统一管理） |
| `backend/migrations/*`（约 12 个文件） | `PRAGMA table_info`、`sqlite_master`、`INTEGER PRIMARY KEY AUTOINCREMENT` | 标记为历史一次性脚本，不参与 MySQL 启动；新环境统一由 `create_all()` + Alembic 管理 |
| `backend/dist/init_on_install.py` | 建表 DDL 含 `AUTOINCREMENT` | 打包安装若需支持 MySQL，改为方言化 DDL 或仅保留 SQLite 分支 |
| `backend/archive/sync_wekan_to_kanban.py` | `sqlite3.connect(DB_PATH)` 直连写库 | 改为通过 SQLAlchemy 引擎/连接串写库，保留 `wekan_id` 增量与评论数回填逻辑；同步写库改为事务批量提交 |

### 3. 依赖与部署配置

- `backend/requirements.txt` 取消 `PyMySQL==1.4.6` 注释（当前是注释状态）
- `backend/.env`（或系统环境变量）设置：

```bash
DATABASE_URL=mysql+pymysql://topo_user:strong_password@127.0.0.1:3306/topo_system?charset=utf8mb4
```

- 关闭重复的 5000 端口进程，保证单一应用实例（或做好连接池与事务边界后再扩实例）

## 五、数据迁移步骤

### 阶段一：准备与备份

1. 选停机窗口，停止后端服务与全部定时任务/同步脚本（避免迁移期间写入）。
2. **用在线备份 API 备份 SQLite**（不要用 `cp`，WAL 下可能不一致）：

```bash
python -c "import sqlite3; s=sqlite3.connect('D:/topo_system/backend/instance/topo_system.db'); d=sqlite3.connect('D:/topo_system/backend/backups/topo_system_pre_mysql_20261225.db'); s.backup(d); d.close(); s.close()"
```

3. 记录基线统计：表数量、每张表行数、关键表行数与 `wekan_id` 绑定数。

### 阶段二：建库建账号

```sql
CREATE DATABASE IF NOT EXISTS topo_system
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

CREATE USER IF NOT EXISTS 'topo_user'@'127.0.0.1' IDENTIFIED BY 'strong_password';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES
  ON topo_system.* TO 'topo_user'@'127.0.0.1';
FLUSH PRIVILEGES;
```

`my.cnf` 建议：

```ini
[mysqld]
character-set-server = utf8mb4
collation-server = utf8mb4_0900_ai_ci
default-time-zone = '+08:00'
innodb_buffer_pool_size = 1G          # 按内存 50%~70% 调整
innodb_flush_log_at_trx_commit = 1
max_connections = 100
slow_query_log = ON
long_query_time = 1
log_bin = mysql-bin
binlog_format = ROW
expire_logs_days = 14
# 兼容既有宽松 GROUP BY 写法（上线后逐步清理再收紧）
sql_mode = STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION
```

### 阶段三：建表与导数据

1. 用 SQLAlchemy 在 MySQL 上建表（确保 `enhanced_app.py:80-87` 的引擎条件化改造已完成，且所有模型已导入）：

```python
from enhanced_app import db, app
with app.app_context():
    db.create_all()
```

2. 编写一次性迁移脚本 `scripts/migrate_sqlite_to_mysql.py`，按依赖顺序逐表搬运：

   - 读取 SQLite 全部表，按外键拓扑排序（先主表后从表），或临时 `SET FOREIGN_KEY_CHECKS=0`，导完再 `=1` 并执行外键校验
   - 每表分批 `INSERT`（每批 500~1000 行），**显式保留原 `id`**，保证 `rd_kanban_items.id`、`wekan_id`、评论 `item_id` 等关联不变
   - 类型转换：`INTEGER` 布尔列保持 0/1；`DATETIME` 保持 `YYYY-MM-DD HH:MM:SS` 北京时间字符串；`tags` 等 JSON 文本原样搬运；空字符串与 `NULL` 按原样处理（MySQL 严格模式下需修正超长字符串/非法日期）
   - 导完执行 `ANALYZE TABLE`

3. 校验脚本（必须全部通过才切换）：

```sql
-- 表数量应为 102
SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='topo_system';
-- 逐表行数与 SQLite 基线对比（重点）
SELECT 'attendance_records', COUNT(*) FROM attendance_records
UNION ALL SELECT 'rd_kanban_comments', COUNT(*) FROM rd_kanban_comments
UNION ALL SELECT 'rd_kanban_items', COUNT(*) FROM rd_kanban_items
UNION ALL SELECT 'wiki_pages', COUNT(*) FROM wiki_pages
UNION ALL SELECT 'activities', COUNT(*) FROM activities
UNION ALL SELECT 'audit_logs', COUNT(*) FROM audit_logs;
-- 评论数一致性校验
SELECT COUNT(*) FROM rd_kanban_items i
WHERE i.comment_count <> (SELECT COUNT(*) FROM rd_kanban_comments c WHERE c.item_id = i.id);
```

   另需核对：`rd_kanban_items` 中 `wekan_id IS NOT NULL` 的记录数、用户/JWT 相关表、权限模板表、ERP 18 张扩展表。

### 阶段四：切换与验证

1. 设置 `DATABASE_URL` 指向 MySQL，重启后端（单进程）。
2. 冒烟测试清单：
   - 登录 / JWT 签发与 `/api/auth/me`
   - `/api/rd-kanban/1` 卡片与评论数显示（重点核对 IPFIX 10 条、1588v2 PTP 8 条、ERPS 7 条）
   - 卡片新增/编辑/评论增删（验证 `comment_count` 联动）
   - 项目管理、Bug、考勤、物料 ERP、合同、知识库列表与写入
   - 系统监控/健康检查 `/api/health`
3. 观察 1~2 个业务周期：错误日志无 `OperationalError`、慢查询日志无异常、连接池无耗尽。
4. 运行一次 WeKan 增量同步脚本（MySQL 版），确认 0 新增 / 0 更新（幂等）。

## 六、运维配套

- **备份**：每日 `mysqldump --single-transaction --routines --triggers --master-data=2` 全量 + binlog 增量，实现 PITR；定期恢复演练
- **监控**：MySQL 连接数、InnoDB Buffer Pool 命中率、慢查询、锁等待；应用层记录 SQL 耗时
- **安全**：`topo_user` 最小权限；密码放入环境变量或密钥管理，不入库不进 Git；开启审计日志
- **扩展**：后续按模块拆分只读报表账号，必要时引入 Redis 缓存统计结果（项目 requirements 已含 redis）

## 七、风险与回滚

| 风险 | 应对 |
|---|---|
| MySQL 严格模式拒绝超长字符串/非法日期 | 迁移前用脚本扫描超长 VARCHAR 与非法 `0000-00-00` 日期并清洗；必要时先临时放宽 `sql_mode` |
| `ONLY_FULL_GROUP_BY` 导致部分统计 SQL 报错 | `my.cnf` 暂不启用，上线后按慢查询/报错逐条修正再收紧 |
| SQLite `datetime('now')` 为 UTC、MySQL `NOW()` 依赖会话时区 | 连接统一 `time_zone='+08:00'`，并改由 Python 生成北京时间，避免 8 小时偏差 |
| 外键顺序导致导入失败 | 临时关闭 `FOREIGN_KEY_CHECKS`，导入后开启并逐表校验 |
| 迁移后功能异常 | **回滚成本极低**：保留原 SQLite 文件只读，去掉/注释 `DATABASE_URL` 即回到原库；建议切换后保留原库 2~4 周 |

## 八、验收标准

- [ ] 102 张表全部建立，逐表行数与基线一致
- [ ] 外键、索引、唯一约束完整，无孤儿记录
- [ ] IPRAN 看板 197 张卡片、评论数与实际评论条数零偏差
- [ ] 全部核心模块读写冒烟通过，无方言报错
- [ ] WeKan 同步脚本在 MySQL 下幂等
- [ ] 全量备份 + binlog 恢复演练成功
