# IPFIX 调试报告 — iPMF2 采样 FG 73 挂在 ctx15

> 平台：Broadcom DNX SDK 6.5.18（Jericho2 / JR2 A0）路由器驱动
> 模块：`dnx_init/src/pp/oam/psn_ipfix_npu.c`
> 调试日期：2026-11-12（当日第 3 次修订：SDK + cint 取证后回退 OutPort 方案）
> 现象：IPFIX 采样配置齐全（iPMF2 采样 FG 命中、mirror 目的/速率写硬件成功），但 **Eventor（端口 400）始终收不到采样副本**，即不导出。

> **修订说明**：上一版把 ePMF 判别量改成 `OutPort=Eventor 400`。经阅读 SDK
> `field_map_data.c` / `field_map_qual.c` / `mirror_profile.c` 与官方 cint
> `cint_ipfix_field.c` 后确认：该方向错误，且 cint 权威配置就是
> `RepCopy=StatSample(3)`。本版已回退，详见 §5、§6、§9。

---

## 1. 问题定位目标与待查点

采样副本要经过三个阶段才会被导出：

```
入向:  iPMF2 采样 FG (fg=73, ctx=15) 命中 -> StatSampling 动作产生副本
        \
         v
出向:  副本到达 IPFIX_RX_ePMF (ctx=10) -> presel 17 把 IPv4 路由进 ctx10
        -> entry 0x11f 用 RepCopy=StatSample(3) 匹配副本 -> 命中则触发 AceEntryId
           -> bcmFieldAceContextIpfixRx -> 记录构建 -> Eventor 聚合 -> 导出
```

待查三点（二分法）：

| # | 怀疑点 | 说明 |
|---|--------|------|
| (a) | iPMF2 不产生副本 | StatSampling 动作是否真触发、副本是否产生 |
| (b1) | 副本进不了 IPFIX_RX_ePMF | presel 17 的 ForwardingType 匹配 / ctx 选择 |
| (b2) | 副本判别量错配 | entry 0x11f 的 `RepCopy` 匹配条件与副本 FTMH `TM_ACTION_TYPE` 不一致 |

**必须区分两条完全不同的报文路径**（本次核实最重要的概念修正）：

| | 采样副本 IPFIX_RX | 导出报文 IPFIX_TX |
|---|---|---|
| 产生 | iPMF2 `bcmFieldActionStatSampling` → mirror 复制业务报文 | Eventor builder 组包注入 `PTCH2+ETH+IPv4+UDP+IPFIX` |
| Eventor 400 的角色 | **目的地/出口**（`mdest.gport=400`、`mhdr.tm.out_vport=400`） | **入口/in-port**（从 400 注入） |
| 是否经 IP forwarding | **否**，直接送 Eventor 聚合 | **是**：400 → in-RIF 4000 → collector /32 host → 平台 FEC → out-RIF/ARP → 物理口 |
| DMAC | 原始业务报文的 DMAC | `02:00:00:00:00:40`（= in-RIF myMac，触发本机三层转发） |
| 被哪个 FG 处理 | **ePMF `IPFIX_egress`/ctx10**（打 `bcmFieldAceContextIpfixRx`） | iPMF1 `ipfix_tx_fg`（`InPort=400` + `L4DstPort=4739`）及采样排除 entry |
| 日志证据 | `mirror=0x3c800001 gport=0x6c000190` | `export route: keep platform host intf=0x20018f9e` |

> 因此"400 是入口不是出口"**只对导出报文成立**；对 ePMF 正在处理的采样副本，
> 400 就是它的 TM destination。把导出报文的转发链套到采样副本上，会得出错误的
> 判别量结论（见 §9.2）。

---

## 2. 调试手段：A/B 单变量对照

为避免污染变量，两个开关相互独立、默认关闭、一次 reboot 只开一个：

- **A/B 1**：把 stat-sample 的 mirror 目的从 Eventor 400 改到物理口 13（`mdest.gport` + 副本头 `out_vport`），用来确认"副本是否真的产生并从物理口出"。
- **A/B 2**：在 `IPFIX_RX_ePMF` 的 FG 里额外加一条**全通配 entry**（prio=10，无 action，只统计 hit），用来确认"ctx10 是否有流量"。

宏定义：`PSN_IPFIX_PROP_DBG_MIRROR_PORT`、`PSN_IPFIX_PROP_DBG_EPMF_WILD`。

---

## 3. A/B 1 结果：证伪 (a)，副本确实产生

日志（mirror 目的切到 port 13 跑流量）：

```
[ipfix][psn_sample_field][2163]: sample ok: stage=12 mirror=0x3c800001 fg=73 ctx=15 ifs=1 rate=1/100
... EPNI_EtppDecAboveThInt 中断风暴 (id=1105, "Check for misconfiguration in ETPP")
```

- `EPNI_EtppDecAboveThInt` 是 ETPP（出向流水线）解码器超限中断，**副本确实抵达了出口 ETPP**，证明 iPMF2 `StatSampling` 动作产生了副本 → **(a) 不成立**。
- 中断来源：副本按 Eventor 出口 encap 封装，对前端面板口 13 非法被 ETPP 丢弃（属预期，仅用于确认副本存在）。

结论：**副本产生没问题，问题在出向 (b)**。

---

## 4. A/B 2 结果：通配 entry 只能证明 ctx10 有流量

回退 A/B 1（恢复 Eventor 400），硬编码打开 A/B 2，reboot 后跑流量：

```
[ipfix] sample-path:        fg=73 ctx=15 stage=12 entry_hit=1/1 bmp0=0x1 rv=0 (read+flush)
[ipfix] epmf-copy:   entry=0x11f hit=0x0 rv=0 (read+flush)
[ipfix] epmf-wildcard(A/B2): entry=0x120 hit=0x1 rv=0 (read+flush)
```

| 指标 | 值 | 含义 |
|------|-----|------|
| `sample-path` (iPMF2 FG 73) | hit=1/1 | iPMF2 采样 FG 命中 ✓ |
| `epmf-copy` (entry 0x11f) | hit=0x0 | 副本未被该 entry 识别 ✗ |
| `epmf-wildcard` (entry 0x120, 全通配) | hit=0x1 | **ctx10 有流量**，但不能区分来源 ✓? |

> **重要更正**（用户指出，SDK 证实）：presel 17 是
> `ForwardingType=Ip4, qual_mask=0`（全通配），**所有 IPv4（含原始业务报文和副本）
> 都进 ctx10**。通配 entry（prio=10）会匹配所有未命中 prio=1 entry 的报文，
> 因此 `epmf-wildcard hit=0x1` 只说明"ctx10 有流量"，**不能证明副本在 ctx10**，
> 也不能证明"副本的 RepCopy ≠ entry 期望值"。旧版 §4 的推论作废。

### 4.1 历次换判别量均不命中（时间线）

| 轮次 | entry 0x11f 配置 | `epmf-copy hit` | 说明 |
|------|------------------|-----------------|------|
| 原始 | `RepCopy=StatSample(3), mask=3` | 0x0 | cint 原值；当时仍有 `get+REPLACE` 改 rate 的缺陷 |
| 第 2 轮 | `RepCopy=Mirror(2), mask=3` | 0x0 | 无 SDK 依据的推断 |
| 第 3 轮 | `OutPort=400, mask=0xFFF` | 未验证 | SDK 证明编码错误（§9.2），已回退 |
| 第 4 轮 | **恢复 `RepCopy=StatSample(3), mask=3`** | **仍 `0x0`** | 已编译部署（行号后移），假设被否证（§10） |

关键点：**rate 缺陷修复（创建时直接下发 1/N、取消 `HOLD+REPLACE`）之后，
从未重新测过 cint 原值 `StatSample(3)`**。旧 `get+REPLACE` 会把
`mirror_dest_id`/`IS_STAT_SAMPLE` 丢失、写到错误的 profile / `snif_type`，
而 `snif_type` 正是副本 FTMH `TM_ACTION_TYPE=3` 的索引条件（§9.3）。
**但第 4 轮实测证明：即使 rate 修复、cint 原值恢复、Eventor builder 正常
配置，`StatSample(3)` 依旧不命中 → "REPLACE 写坏 snif_type" 不是全部原因，
该假设作废。** 至此 3、2 均试过不命中，必须停止猜 qualifier，改为直接测量
副本真实 `TM_ACTION_TYPE`（§10 的 A/B 3 探针）。

---

## 5. 根因分析

### 5.1 iPMF2 FG 73 的健康状况（挂在 ctx15）

`debug ipfix all`（mask=0x10）的 context 池打印显示：

```
[iPMF2] USED=64 FREE= 0 TOTAL=64 (100% used)  <<< iPMF2 FULL
[ipfix]   fg=73  name="ipfix_rx_fg" type=0 stage=12 quals=1 kquals=1 actions=2 kactions=2
[ipfix]      kq[0] type=980 input=2 arg=65535 off=65535
[ipfix]      act[0] type=675 pri=0xc0000000
[ipfix]      act[1] type=2123 pri=0xc0000000
[ipfix] === ctx=15 attached_fg=2 tcam_fg=2 ===
```

- **iPMF2 池 64/64 满**：被 `srv6_ioam_ipmf2_sidN`、`SRv6_*` 等占满，属平台容量观察。
- **FG 73 不受影响**：`reuse=1` 挂在已存在的 ctx15（"ipv4"），**不新分配 context**。
- `sample-path entry_hit=1/1` 确认命中 → 采样动作触发、副本产生。**iPMF2 侧健康。**

### 5.2 真正的卡点：副本 FTMH 的 `TM_ACTION_TYPE` 是否为 3

`bcmFieldQualifyRepCopy` 在 ePMF 读的是 **FTMH `TM_ACTION_TYPE`（2bit，
`jr2_a0_data_field_map.c:4526-4530` offset 1202 size 2）**，映射见
`field_map_data.c:1171`。枚举 `Forward=0 / Snoop=1 / Mirror=2 / StatSample=3`。

`TM_ACTION_TYPE=3` 不是由 `bcmFieldActionStatSampling` 直接写的：

- `bcmFieldActionStatSampling` 写的是 25bit `A_STATISTICAL_SAMPLING`
  （`field_map_data.c:1706/1864` → `field_map_cb.c:529
  dnx_field_convert_ingress_sniff_gport_to_code`），内容是
  `snif_code = SNIF_PROFILE_START_IND + BCM_GPORT_MIRROR_GET(gport)`，
  再加 `value[1]=5` 左移 `mirror_qualifier_offset(=9)`；它**只校验
  `BCM_GPORT_IS_MIRROR`，不校验 gport 是否 STAT_SAMPLE 子类型**。
- `TM_ACTION_TYPE=3` 由 **mirror destination 创建时的
  `BCM_MIRROR_DEST_IS_STAT_SAMPLE`**，经
  `dnx_mirror_header_stamping_set()`（`mirror_profile.c:1109-1162`）写入
  `SNIF_SYSTEM_HEADER_TABLE.TM_ACTION_TYPE`，表键为
  `SNIF_COMMAND_ID(snif_code) + SNIF_TYPE`。
- 产品 `mdest.flags = IS_STAT_SAMPLE | TUNNEL_WITH_ENCAP_ID`（`psn_ipfix_npu.c:1915`）、
  `entry_action[0].value[0] = st->lMirrorDestId`、`value[1]=5` 与 cint 完全一致。

> **对 `mirror flags=0x400` 读回的更正**：`bcm_mirror_destination_get()` 内部
> init 整个结构、**不回填 `mirror_dest_id` 与 `IS_STAT_SAMPLE`**
> （`mirror.c:933-948`、`mirror_profile.c:251-259`）。所以读回 `0x400`
> （仅 `TUNNEL_WITH_ENCAP_ID`）**不能证明硬件未设 STAT_SAMPLE**。旧版 §5.2
> 据此推断"SNIF_TYPE 没落到 STAT_SAMPLE"作废。

**因此最可能的根因**：旧 `psn_mirror_rate_apply` 的 `get+REPLACE` 把
`snif_code`/`snif_type` 写到了别的 profile，副本取到的系统头里
`TM_ACTION_TYPE ≠ 3`。该路径已删除（创建时直接下发真实 1/N），但修复后
一直用的是 `Mirror(2)` / `OutPort(400)`，**没有重测过 3**。

补充（SDK 限制，供后续排查）：JR2 A0 上 `bcmFieldActionRepCopy`
（iPMF3 主动写 `A_TM_ACTION_TYPE`）是 **J2C-only、不可用**
（jr2_a0 只有 ACE stage 有该 action，j2c_a0 才有 IPMF3 项；
`cint_field_outbound_mirror_save_iqm.c:94/617` 用 `bcm_field_action_info_get`
探测）。故本板无法在 ingress 侧强制给副本打 3；且 `mirror.c:1716-1723`
把 1/2/3 都折叠为 `IS_SNIF=TRUE`，2/3 细分不保证随包保留。

---

## 6. 修复

### 6.1 恢复 cint 权威配置 `RepCopy=StatSample(3)`（撤回 OutPort 方案）

`psn_egress_field` 中 FG 声明、attach、entry 三处全部恢复：

```c
fg.qual_types[0] = bcmFieldQualifyRepCopy;
att.key_info.qual_types[0] = bcmFieldQualifyRepCopy;
att.key_info.qual_info[0].input_type = bcmFieldInputTypeMetaData;

ent.entry_qual[0].type     = bcmFieldQualifyRepCopy;
ent.entry_qual[0].value[0] = bcmFieldRepCopyTypeStatSample;   /* 3 */
ent.entry_qual[0].mask[0]  = 3;
```

与 `cint_ipfix_field.c:1023/1061/1123-1125` 逐字一致。ACE 动作
（`bcmFieldActionAceEntryId` → `bcmFieldAceContextIpfixRx`）和 presel
（`ForwardingType=Ip4, mask=0`）本来就与 cint 一致，未改动。

### 6.2 补齐 `psn_eventor_config` 的 BUSY 可见性（用户发现，已落地）

核实属实：`psn_eventor_config` 函数体内**无任何日志**，`active_get` 读到
已激活时静默 `return BCM_E_BUSY`；两处调用点（`psn_npu_ipfix_interface_set:2846`、
`psn_npu_ipfix_export_set:2635`）都用 `(void)` 吞掉返回值；
`psn_eventor_activate` 在 active=1 时只同步软件标志。DNX 无
`active_set(0)`，激活不可逆，只能 reboot 清除。

改动：
- `psn_eventor_config` 的 BUSY 分支补 `PSN_IPFIX_DBG("eventor_config: BUSY ... need reboot")`；
- 两处调用点改为检查返回值，失败时打印
  `export_set/interface_set: eventor_config rv=%d (BUSY=%d: builder locked ... need reboot)`。

### 6.3 回退 A/B 1（恢复默认 Eventor 400）

`mdest.gport` 与副本头 `out_vport` 恢复为 `st->lEventorPort`，消除 port 13 上的
`EPNI_EtppDecAboveThInt` 风暴。属性开关保留但默认 0。

### 6.4 A/B 2 暂留硬编码打开

`if (soc_property_get(...))` 改为 `if (1)`。注意其 hit 只证明 ctx10 有流量，
不作副本判据。测试结束后还原。

### 6.5 补充 ePMF context 池打印

`psn_npu_ipfix_field_ctx_usage_print` 新增第 4 个 stage `bcmFieldStageEgress`，
容量用 `dnx_data_field.base_epmf.nof_contexts_get(unit)` 取真实值。

---

## 7. 验证步骤（待执行，**必须先 reboot**）

Eventor 激活不可逆：上一轮 A/B 测试若已激活，本轮 `psn_eventor_config` 会
返回 `BCM_E_BUSY`、builder 不重配，软件 `active=1` 看似正常但 header 是旧的。
**reboot 后重新下发** template → export → sampler → interface，并确认日志：

```
eventor_config: BUSY ...        <- 不应出现；出现则仍未清干净
```

跑流量后 `debug ipfix all`：

1. **`epmf-copy: entry=0x11f hit` 由 `0x0` → `0x1`**（核心判据：副本带
   `TM_ACTION_TYPE=3` 经过 ePMF 并被打了 ACE 标记）
2. **真实导出**：collector 侧 `tcpdump -i any udp port 4739`（源 192.1.2.2，
   目的 192.1.2.1:4739）收到 IPFIX v10；`show counters full` 里 collector
   物理出端口 TX 256-511B 帧增量与采样副本数（约 600pps）对应
3. `epmf-wildcard(A/B2)` 仍命中（仅确认 ctx10 活跃，不作副本判据）
4. ePMF context 池打印中 `IPFIX_RX_ePMF`（ctx=10）已建、池余量充足

**判定矩阵**（若 `epmf-copy` 仍 `0x0`）：

| 现象 | 含义 | 下一步 |
|------|------|--------|
| `epmf-copy` 0x0，日志有 `eventor_config: BUSY` | builder 被旧激活锁住 | reboot 从干净状态重下发 |
| `epmf-copy` 0x0，BUSY 无 | 副本 FTMH 的 `TM_ACTION_TYPE` 不是 3 | 查 mirror `SNIF_COMMAND_ID/SNIF_TYPE` 与 `st->lMirrorDestId` 是否 STAT_SAMPLE 子类型；用 `bcmFieldQualifyDstPortRaw=400`（16bit DST_SYS_PORT，无需转换）作**临时诊断 entry** 验证副本确实到 ePMF；注意 JR2 A0 无 `bcmFieldActionRepCopy` |
| `epmf-copy` 0x1 但仍不导出 | ePMF 已打 ACE 标记，下游问题 | 查 `bcmFieldAceContextIpfixRx` / Eventor context/builder / collector 路由 |
| 通配 entry 也 0x0 | ctx10 无流量，presel/ctx 选择问题 | 查 presel 17 与 `IPFIX_RX_ePMF` context attach |

---

## 8. 遗留 & 清理

- [ ] 验证通过后，把 A/B 2 的 `if (1)` 还原为 `if (soc_property_get(unit, PSN_IPFIX_PROP_DBG_EPMF_WILD, 0))`。
- [ ] 若 `RepCopy=StatSample(3)` 仍不命中且需按端口判副本，用
      `bcmFieldQualifyDstPortRaw`（`DNX_FIELD_QUAL_DST_SYS_PORT`，16bit，
      EPMF offset 2343，无需 gport 转换）配 `value=400, mask=0xFFFF`；
      **不要**用 `bcmFieldQualifyOutPort`（8bit OUT_PP_PORT + LOCAL GPORT 转换）。
- [ ] iPMF2 上下文池 64/64 满属平台容量告警，后续需新分配 iPMF2 context 会失败。

---

## 9. SDK / cint 核实结论（本轮新增）

### 9.1 cint 权威配置

`/ipran/router-driver/trunk/src/examples/dnx/ipfix/cint_ipfix_field.c`：

| 项 | 值 | 行号 |
|---|---|---|
| ePMF FG stage / name | `bcmFieldStageEgress` / `"IPFIX_egress"` | 1018 / 1034 |
| FG qualifier | `bcmFieldQualifyRepCopy`（仅 1 个） | 1021-1023 |
| FG action | `bcmFieldActionAceEntryId` | 1025 |
| attach input_type | `bcmFieldInputTypeMetaData` | 1061 |
| context name | `"IPFIX_RX"` | 1048 |
| presel | `ForwardingType=Ip4, qual_mask=0` | 1088-1091 |
| **entry** | **`RepCopy=StatSample(3), mask=3`** | **1123-1125** |
| ACE | `bcmFieldActionAceContextValue = bcmFieldAceContextIpfixRx` | 1005-1006 |
| cint 文件头注释 | `3. ePMF: Qualifier - Snooped Copy / Action - Set ASE_Context` | `cint_ipfix.c:19-21` |

**结论：官方 ePMF 只用 `RepCopy=StatSample(3)` 识别副本，不用任何端口/MAC/RIF
qualifier。** 产品代码本来就是照抄它的，两次改判别量都是偏离。

### 9.2 对"OutPort=400 是错误方向"的核实：结论对，论据需修正

用户的**结论成立**（`OutPort=400` 确实错），SDK 给出的真实原因与用户论据不同：

- `bcmFieldQualifyOutPort` → `DNX_FIELD_QUAL_OUT_PP_PORT`，**8bit**
  （`field_map_data.c:1198`、`jr2_a0_data_field_map.c:4964-4968` offset 2367），
  转换函数 `dnx_field_convert_gport_to_port_without_core` 要求 **LOCAL GPORT**，
  输出的是 **pp_port**（`field_map_cb.c:436-390`）。
- 裸填 `400` 被当作 logical port 400 再转成它的 pp_port；而 Eventor 400 的
  pp_port **不是 400**（板级 `EVENTOR.0:core_0.254`，`psn_build_tx_header`
  用 `bcm_port_get(unit, 400, ..., &map)` 取 `map.pp_port` 填 PTCH2
  `In_PP_Port`）。`mask=0xFFF` 也超出 8bit。
- 用户论据"副本在 ePMF 看到的 OutPort 已被 IP forwarding 改成平台 FEC 出端口"
  描述的是 **IPFIX_TX 导出报文**（`keep platform host intf=0x20018f9e` 那条链），
  不是 ePMF 处理的 **IPFIX_RX 采样副本**；后者不经 IP forwarding，TM
  destination 就是 Eventor 400。两条路径见 §1 表格。
- 但用户"400 是入口不是出口"的直觉有可取处：对导出报文成立。若要按端口判
  **采样副本**，ePMF 里正确的是 `bcmFieldQualifyDstPortRaw`（DST_SYS_PORT，
  16bit，无转换）配 400，而非 `OutPort`。

### 9.3 对三个替代方案的核实：均不可落地

| 方案 | 用户建议 | SDK 核实结果 |
|---|---|---|
| **A. InPort=400** | FG/attach/entry 用 `bcmFieldQualifyInPort`，全掩码，"与采样 FG 排除 entry 同范式" | ❌ **ePMF 不支持 `bcmFieldQualifyInPort`**。`dnx_epmf_meta_qual_map`（`field_map_data.c:1168-1251`）无此项，只在 IPMF1(`:951`)/IPMF2-3(`:1071`) 有；`field_map_qual.c:1722/1764` 会报 `"BCM Qualifier %s is not supported for stage: %s!"`，`bcm_field_group_add`/attach **直接失败**。cint 的 `InPort + mask=-1 + prio=199` 是 **iPMF1** 的"排除 Eventor 导出包"entry（`cint_ipfix_field.c:210/602-616`），stage 不同不能照搬。InPort 编码还是 PP-port+core 的 LOCAL GPORT，也不是裸 400 |
| **B. InRif=4000** | `bcmFieldQualifyInRif` + `st->lIngressRif` | ❌ **本 SDK 无 `bcmFieldQualifyInRif` 枚举**（`include/bcm/field.h` 全文无），编译失败。语义对应 `bcmFieldQualifyInInterface=875`（`:2930`，EPMF 有效，`field_map_data.c:1195` → `GLOB_IN_LIF_0`），但值须为 `BCM_L3_ITF_VAL_GET(intf)` 编码的 RIF；且 **4000 是导出报文 IPFIX_TX 的 in-RIF**，采样副本的 in-LIF 是原业务口的，不是 4000 |
| **C. DstMac** | `02:00:00:00:00:40` + `bcmFieldInputTypeMetaData` | ❌ 该 MAC 是 **Eventor builder 注入的导出报文 DMAC**（`psn_ipfix_npu.c:479-481` 的 TX header，必须等于 in-RIF myMac 才触发三层转发），采样副本 DMAC 是原业务报文的。且 ePMF 的 header 类 qualifier 需 `bcmFieldInputTypeLayerFwd/LayerAbsolute`（`field_key.c:1789-1793`），不是 MetaData；用户给的 value 拆分（高 32 位/低 16 位）也不符合 6 字节 DMAC 编码 |

ePMF 有效 qualifier 依据：`field_map_data.c:1168-1251`（约 80 项，
含 `RepCopy`/`SrcPort`/`DstPort`/`OutPort`/`InInterface`/`UDH*`/`AceEntryId`
等）+ `dnx_global_qual_map`（header/layer-record 全 stage）+ 自定义 qualifier；
presel 仅 `PortClassPacketProcessing`/`PortClassTrafficManagement`/`ContextIdRaw`
（`dnx_epmf_cs_qual_map:280-282`）。

### 9.4 `psn_eventor_config` BUSY 隐患：核实属实，已修复

| 事实 | 证据 |
|---|---|
| 函数返回 `INT32`，体内**无任何 `PSN_IPFIX_DBG`** | `psn_ipfix_npu.c:557-595`（旧） |
| `active_get` 已激活 → 静默 `return BCM_E_BUSY` | `:569-571` |
| 两处调用 `(void)` 忽略返回值 | `:2635`（export_set）、`:2846`（interface_set） |
| `psn_eventor_activate` active=1 只同步标志 | `:617-623` |
| 激活不可逆，`active_set(0)` 不支持，只能 reboot | `:28`、`:599-606`、`:2437` |

已按 §6.2 落地日志。**若日志出现 BUSY，必须 reboot**，否则即使 ePMF 命中，
builder header 仍是旧的，也不会导出。

### 9.5 其他核实

- `bcmFieldActionStatSampling` 的 `value[0]` 是 mirror gport、`value[1]=5`，
  cint（`cint_ipfix_field.c:570-574`）与产品（`psn_ipfix_npu.c:1672-1674`）一致。
- `mdest.flags` 含 `BCM_MIRROR_DEST_IS_STAT_SAMPLE`：`cint_ipfix_field.c:916`
  与产品 `:1915` 一致；`mirror_header_info_set` 只在 `ipfix_v2=1` 时调用
  （JR2 A0 上 `ipfix_v2=0`，跳过），故不存在"双 FTMH 读到原始报文
  Forward/Snoop"的 v2 坑。
- `bcmFieldAceContextIpfixRx=12` 落到 ETPP PRP2 的
  `IPFIX_RX_PACKET`（`field_map_cb.c:1689-1694`）；命中不要求副本带
  UDH/learn/mirror header，纯靠 `RepCopy` + presel。
- `InPort + 0xFFFFFFFF` 全掩码在产品里对应 `psn_ipfix_npu.c:2112-2118`
  的 iPMF2 排除 entry（prio 199，无 action），**与 ePMF 无关**。

---

## 10. 第 4 轮实测（2026-11-12 晚）：cint 原值仍不命中 + 计数器误读纠正

### 10.1 日志判读

新代码**已编译部署**（行号整体后移：`psn_sample_field][2195]`、
`psn_mirror_rate_confirm][1791]`、`psn_egress_field][1228]`、
`psn_npu_ipfix_export_set][2640]`、`psn_eventor_ingress_setup][759]`、
`psn_ipfix_export_route_setup][886]`，与新增注释/日志行数吻合）。

```
[ipfix] sample-path: fg=73 ctx=15 stage=12 entry_hit=1/1 bmp0=0x1 rv=0
[ipfix] epmf-copy: entry=0x11f hit=0x0 rv=0 (read+flush)
[ipfix] epmf-wildcard(A/B2): entry=0x120 hit=0x1 rv=0 (read+flush)
[ipfix] mirror: dest=0x3c800001 rate=167772/16777215 (~1/100) flags=0x400 ...
```

| 观察 | 结论 |
|---|---|
| `RepCopy=StatSample(3)` 恢复后 `epmf-copy` 仍 `0x0` | **§9.1/§9.3 的假设被否证**：rate 修复 + cint 原值均不足以让副本带 3 |
| 无 `eventor_config: BUSY`、无 `eventor_config rv=` | 本轮 `psn_eventor_config` 返回 `BCM_E_NONE`，builder 已配置 **（BUSY 隐患未触发）** |
| `sample-path entry_hit=1/1` | iPMF2 采样 FG 命中，副本产生侧正常 |
| `epmf-wildcard hit=0x1` | 仅证明 ctx10 有流量（被原始业务报文污染），**不能证明副本在 ctx10** |
| `active=1`、`txfg=0`、`eventor=0`、`owned=0` | 均正常：tx FG 默认关（只影响打戳）、eventor 是 RX context id、复用平台 FEC |

### 10.2 计数器误读纠正（重要）

旧版多处写"eth9 约 31k pps 的 256-511B 帧说明镜像副本已到达 Eventor 端口"，
**该结论错误**：

- eth9 `RX 31,007 / TX 31,007`、eth10 `RX 30,007 / TX 30,006` 近乎对称 →
  是仪表打的**双向业务流**（采样口 `sysport=10` 入向，eth9 为对端/导出口），
  不是副本。
- 采样率 1/100，副本应约 **300 pps**；副本走内部 Eventor 口 400，
  **不支持 MIB 统计**（日志 `port 400 is not supported for statistics`），
  根本不会出现在 eth1/eth9/eth10 的物理口计数里。
- 所有物理口的 64B / 65-127B 帧计数为 0 或个位数 → **没有任何 IPFIX
  导出报文产生**（导出报文是小车 UDP 4739，不会是 256-511B）。
- 三次 `show counters full` 的 "Diff from last call" 列与累计值同值，
  只有 Rate 列可信且三次稳定（1001 / 31,00x / 30,00x pps），无新增流。

**修正结论：业务流正常双向转发，但副本与导出报文均无证据；此前
"副本已到达 Eventor" 的判据不成立，不能作为排除 (a) 的依据。**

### 10.3 落地：A/B 3 逐值探针（一次定案，零风险）

不再猜 qualifier。在 `IPFIX_RX_ePMF` FG 里加 3 条**只读、无 action** 探针，
精确匹配 `RepCopy=Forward(0)/Snoop(1)/Mirror(2)`（`mask=3`，prio 2/3/4），
与主 entry 的 `StatSample(3)`（prio 1）合起来覆盖 FTMH `TM_ACTION_TYPE`
全部 4 个取值，通配 entry（prio 10）作为兜底。一条报文的 RepCopy 唯一，
四条互不抢占；探针无 action，**不改变任何报文处理**。

- 状态字段：`lEpmfProbeEntryId[3]`（`psn_ipfix.h`）
- 建链：`psn_egress_field` 内 A/B 3 块；`psn_egress_field_destroy` 逆序清理
- 打印：`debug ipfix all` 新增 3 行
  `epmf-probe(A/B3): RepCopy=xxx entry=0x... hit=0x... rv=...`
- 另补 `psn_eventor_config` **成功路径日志**
  `eventor_config: context+builder done rv=0 ...`，消除"静默=成功 or 没调用"的歧义

**判定表**（reboot 后看 dump）：

| 探针 hit | 含义 | 下一步 |
|---|---|---|
| 某一条 `1/2/3` hit=0x1 | 副本真实 `TM_ACTION_TYPE` 就是该值 | **把主 entry 改为该值**（cint 的 3 不适用于本板），导出应恢复 |
| 仅 `Forward(0)` + 通配 hit | 副本被读成 0，与原始报文无法用 RepCopy 区分 | 改用 `bcmFieldQualifyDstPortRaw=400`（16bit DST_SYS_PORT，无需转换）作判据 |
| 4 值全 0 但通配 hit | 副本**没进 ctx10** | 查 presel 17 / `ForwardingType=Ip4, mask=0` 对内部 Eventor 副本是否生效，或 Eventor 口绕过用户 ePMF |
| 主 entry(3) hit=0x1 但仍不导出 | ePMF 已打 ACE 标记，下游问题 | 查 `bcmFieldAceContextIpfixRx` / Eventor context/builder / collector 路由 |

### 10.4 待查差异（非本轮主因，登记备查）

`bcm_instru_ipfix_interface_add` 产品只下发 **INPUT**（`flags=INPUT`,
`port=BCM_GPORT_SYSTEM_PORT_ID_SET(sysport=10)`, `interface=in_rif 4000`），
而 cint 下发 **INPUT + OUTPUT** 两次（OUTPUT 用 `port=out_port&0xff`,
`interface=intf_out`）。在 v1 设备（`ipfix_v2=0`）上 SDK 两者都会真正写
ESEM 表（`instru_ipfix.c:1413-1434` → `dnx_instru_ipfix_interface_add_input`
/ `_add_output`）。缺 OUTPUT 可能影响记录里的出接口字段，但不影响
ePMF entry 是否命中，优先级低于 §10.3。

---

## 11. 核实"buffer_size=11 与 packet_copy_size=256 不匹配"假设：不成立

用户提出的假设：副本 256B、Eventor buffer 只有 11 words(44B)，副本塞不进被丢弃，
应把 `buffer_size` 改成 64。经 cint + SDK 双向取证，**该假设不成立，且改 64 有害**。

### 11.1 决定性证据：cint 官方参考实现就是 11 + 256

| 项 | cint 原值 | 证据 |
|---|---|---|
| `buffer_size` | **11**（4-byte words） | `cint_ipfix.c:89-93` 注释 `metadata size = 44 bytes / buffer size = 11`；`:455` 直接赋给 `context_conf.buffer_size`，**无 /4、无 ×4** |
| `packet_copy_size` | **256**（bytes） | `cint_ipfix_field.c:925` `mirror_dest.packet_copy_size = 256; /* Fixed value. */` |
| `thresh_size` | `buffer_size * nof_samples` = 11 | `cint_ipfix.c:319/:461` |
| `header_length` | 48 | `cint_ipfix.c:403/:464` |
| `buffer1/2_start` | 0 / 256（SRAM word 偏移） | `cint_ipfix.c:456-457`；**不是 256 words 的 buffer 大小** |

即 **cint 本身就是 11 words + 256 bytes 并存且能导出**；产品
`PSN_NS_DEFAULT_BUFFER_SIZE 11`（`psn_ipfix.h:32`）是照抄 cint，不是抄错。
用户"若 cint 用 64 说明驱动抄错"的前提不成立。

### 11.2 两者不是同一层概念，SDK 中无关联代码

- `buffer_size` 单位 4-byte words，语义是 **double buffer 中每个 buffer 的容量 /
  单条 IPFIX metadata record 长度**；`include/bcm/instru.h:364-365`
  `buffer size in 4 byte words used for both buffers`。
- `packet_copy_size` 单位 **bytes**，是 **mirror/snoop 侧对原始报文的裁剪长度**；
  `include/bcm/mirror.h:543` "the copied packet will be truncated to the first
  packet_copy_size"；`mirror.c:179-187` 强制它等于
  `dnx_data_snif.ingress.crop_size_get(unit)`（JR2 A0 = 256）。
- **ETPP 把裁剪后的原始包转换成 44B metadata record 再写入 Eventor SRAM**：
  `instru_eventor.c:201-211` "the RX Eventor header (EVPCK) ... will be generated
  by ETPP after the packets are replicated and before they reach the Eventor"；
  `cint_ipfix_函数解析.md:707-709` ETPP 生成 16B EVPCK 头 → Eventor PP port 收到
  44B metadata。硬件**不会把 256B 整包塞进 11 words**。
- 关联代码检索：`src/bcm/dnx/instru/` 内 `crop_size` **0 命中**，
  `src/bcm/dnx/mirror/` 内 `eventor` **0 命中**，examples 内
  `crop.*buffer_size` **0 命中**。SDK 无"按 buffer_size 截断/溢出丢弃"分支。
- SDK 唯一约束是 `thresh_size` 为 `buffer_size` 正整数倍且 ≤400 words
  （`instru_eventor.c:1315-1318`；`nof_samples = thresh_size / buffer_size` 于
  `:1550`），当前 `11*1=11` 合法。

### 11.3 改成 64 反而会破坏导出

1. `buffer_size` 决定 `DBAL_FIELD_RX_BUFFER_TH`（`:2284-2296`）与
   `EVENTOR_SPACE_REGIONS` 的 `BUFFER_END_ADDR`（`:1919-1928`）。改成 64 后
   RX 阈值/槽位变成 256B，而 ETPP 生成的仍是 44B metadata → **记录与阈值错位**。
2. `psn_build_tx_header` 里 `ipfix_len = 16 + buffer_size*nof_samples*4`
   （`psn_ipfix_npu.c:501`），UDP/IP 长度随之回填（`:510-513`）。改 64 会把
   导出报文的 IPFIX/UDP/IP 长度字段写成 16+256=272B，而实际 payload 是 44B →
   **报文长度字段错误，collector 无法解析**。
3. `buffer1_start=0 / buffer2_start=256` 是 bank 内偏移，与 64 无冲突但也不
   需要；cint 的 0/256 配合 11 words 已验证可用。
4. `sflow extended gateway` 的 64 words 是 `48+16` 派生，属不同用例，不能套用。

**结论：不改 buffer_size。** 用户引用的"注释自相矛盾"（`psn_ipfix_npu.c:1987-1989`
"乘积必须与之一致"）确实存在，但错的是**注释的推导**，不是数值；已修正该注释。

### 11.4 "Eventor 通道绕过 ePMF"的前提也无 SDK 证据

用户由 A/B1 对比推出"副本送 Eventor 400 时走专用通道、不经过 ePMF，故
RepCopy 不命中是正常现象"。核实结果相反：

- cint 明确在 **ePMF** 对送 Eventor 的副本打 `bcmFieldAceContextIpfixRx`
  （`cint_ipfix_field.c:1005-1006/1106-1109/1123-1129`，注释 "Qualifier is on
  replica / Snooped IPFIX packets need to be set with ACE Context value"），
  若副本绕过 ePMF，整套 cint ACE 链路就不成立。
- ACE 值落到 ETPP PRP2 的 `IPFIX_RX_PACKET`（`field_map_cb.c:1689-1695`），
  ETPP 据此生成 EVPCK 头；`bcmPortControlIpFixRxEnable` 也是在
  `EGRESS_PP_PORT.ESEM_COMMAND` 上使能（`port.c:2694-2735`）。
- SDK/cint 全库**无** "不走 egress PMF / bypass ePMF" 的注释或实现；
  "内部/recycle port" ≠ 绕过 ePMF。

因此 `epmf-copy hit=0x0` **仍是待解释的异常，不是可放过的正常行为**。
A/B1 对比（物理口 13 时命中、Eventor 400 时不命中）真正提示的是：
**同一副本在不同目的口下，其 FTMH `TM_ACTION_TYPE` 或 ePMF context selection
不同**（Eventor 是内部口，presel 17 的 `ForwardingType=Ip4` 未必选中 ctx10）。
这仍应由 §10.3 的 A/B 3 逐值探针定案，而非据此跳过 ePMF。

### 11.5 用户次要项中成立、已落地的两项

| 用户建议 | 核实 | 落地 |
|---|---|---|
| dump 补 `ucEventorRxEnabled` | 成立，此前 dump 头部无该字段 | 头部新增 `rx_en=%u buf_words=%d buf_bytes=%d` |
| `bcm_port_control_set(IpFixRxEnable)` 返回值 | 成立，失败时静默吞掉、无日志、不阻断 | 改为检查 rv，失败打印 `eventor_rx_enable: FAILED port=%d rv=%d` |
| `builder_set` 返回值被调用方忽略 | 已修（§6.2 两处调用点检查 + 成功日志） | 无需再动 |
| `interface_add` 只下发 INPUT | 成立，cint 下发 INPUT+OUTPUT；v1(`ipfix_v2=0`) SDK 两者都真写 ESEM 表（`instru_ipfix.c:1413-1434`） | 登记为 §11.6 后续排查项，优先级次之 |

### 11.6 下一步优先级

1. **先跑 A/B 3 探针**（§10.3 已落地，零风险）：一次定案副本真实
   `TM_ACTION_TYPE` / 是否进 ctx10。若四值全 0 而通配仍 1，重点查
   **Eventor 内部口的 presel 17 context selection**（而非 buffer_size）。
2. 看 dump 新增的 `rx_en=1` 与 `eventor_config: context+builder done rv=0`，
   确认 RX 使能和 builder 都成功。
3. 若 `rx_en=0` → Eventor 口 ESEM lookup 未使能，ETPP 不生成 EVPCK 头，
   副本进不了 RX channel，这才是不导出的直接原因。
4. 再查 `interface_add` 缺 OUTPUT 映射（v1 设备真实差异），以及
   `BCM_MIRROR_DEST_IS_STAT_SAMPLE` 在 Eventor 内部口路径上的
   `snif_type`/`SNIF_SYSTEM_HEADER_TABLE` 是否匹配。

---

## 12. 外部"博通 88480 芯片资料"复核（结论仍为否证）

用户以 BCM88480(Q2A) 编程指南/设计指南的网页检索结果为依据，重新提出
"Eventor 绕过 ePMF 是架构设计"与"buffer_size 应为 64"两条结论。
对 SDK 源码做独立复核（其中一次不参考任何历史结论、直接读源码）后，
**两条均不成立**。

### 12.1 被引英文原句在本地全库不存在

`"The sample datagram is sent to the eventor with internal information that
includes the eventor RX context."` 在 `/ipran` 的 `.c/.h/.md/.txt/.pdf`
中 **0 命中**（仓库仅有两份 SDK 6.5.26 Release Notes PDF，无芯片编程指南）。
本地 `88480/Q2A` 只出现在芯片型号、`Make.targets`、`.soc` 配置与寄存器数组中。

SDK 里语义最接近的原文是 `instru_eventor.c:201-206`：

```c
/* Define the RX Eventor header (EVPCK) size. (global)
 * Packets that the Eventor receives need to contain this header,
 * which will be generated by ETPP after the packets are replicated and
 * before they reach the Eventor. The destination field is used as the
 * RX channel ID for the received packet.
 */
```

即：**ETPP 在 egress 复制副本之后、送达 Eventor 之前，给它加上 16B EVPCK 头**，
头的 `destination` = RX channel/context id（来自 8bit 虚拟寄存器
`IPFIX_EVENTOR_HEADER`，`instru_ipfix.c:204`、`instru.h:42`）。
`bcm_instru_ipfix_encap_create` 只写一个 EEDB out-LIF，字段是
`DBAL_FIELD_EGRESS_FWD_CODE = IPFIX_RX_FWD_CODE`（`instru_ipfix.c:671-699`），
**不写任何长度/crop/buffer_size 字段**。

"随内部信息直接路由到 Eventor RX context" 描述的是**目的与封装**，
不是"跳过 egress pipeline / 绕过 ePMF"。全库检索
`bypass.*ePMF|不经过.*ePMF|绕过.*ePMF` 在 SDK 代码中 **0 命中**。

### 12.2 cint 的 ACE 链路直接反证"绕过 ePMF"

| 环节 | 证据 |
|---|---|
| FG 建在 ePMF、qualifier 是副本 | `cint_ipfix_field.c:1016-1025` `stage=bcmFieldStageEgress` + `RepCopy` + `AceEntryId` |
| 注释明说给副本打 ACE 位 | `cint_ipfix_field.c:1106-1109` "Snooped IPFIX packets need to be set with ACE Context value for PRP context Selection / Qualifier is on replica" |
| 只对 StatSample 副本挂 ACE | `cint_ipfix_field.c:1122-1129` |
| 主流程注释 | `cint_ipfix_field.c:1180` "Set ePMF to trap IPFIX Rx packet" |
| ACE 语义专门针对送 Eventor | `include/bcm/field.h:29546` "ACE context which is used for Ipfix packet RX - **sent to eventor**" |
| ACE 落到 ETPP PRP2 | `field_map_cb.c:1689-1695` → `IPFIX_RX_PACKET(2)` → `GENERAL___IPFIX_RX`（`egress_ctx_id_field_types_definition.c:47/91`） |
| egress 口 ESEM 使能 | `port.c:2679-2680,2720-2735` 写 `EGRESS_PP_PORT.ESEM_COMMAND=sflow_sample_interface` |

若副本真绕过 ePMF，ACE 不会被应用、`ETPP_PRP2_ACE_CTXT_VALUE` 不会置 2、
`GENERAL___IPFIX_RX` 不会被选中、EVPCK/44B metadata 不会生成，
**Eventor 反而收不到可解析数据**。故 `epmf-copy hit=0x0` 仍是待解释的异常。

### 12.3 网页资料里的三处混淆

1. **"2×256B cells per SerDes"**：属 OTN/SerDes/NIF 侧的 cell 缓冲（流量管理
   架构文档），与 IPFIX Eventor SRAM（4-byte-word 单位）无关；本地无此文本。
2. **"Cropping the packet to 256B"**：是 mirror 侧对**原始报文**的裁剪
   （`cint_ipfix_field.c:925`），不是 Eventor buffer 的内容。
3. **"thresh_size 单位 4-byte words"**：属实（`instru.h:448-449`），
   但它只说明 `thresh_size` 的单位；**推不出** `buffer_size = 256/4`。
   SDK 真正的约束是 `thresh_size % buffer_size == 0`
   （`instru_eventor.c:1315`、RX 分支）与 `nof_samples = thresh_size / buffer_size`
   （`:1550`），上限 400 words。`instru_eventor.c` 全文 `mirror|crop|packet_copy`
   **0 命中**，也没有"副本超过 buffer_size 就丢弃/截断"的分支。

### 12.4 误读源头：cint 自身一处不严谨注释

`cint_ipfix.c:317` 写 `/* Size in bytes of a single metadata packet */`
却紧接着 `int buffer_size = cint_ipfix_basic_info.buffer_size;`，
容易让人把 11 当成**字节**。但同一文件 `:89-93` 明确
`buffer_size: in words (4 bytes) / metadata size = 44 bytes / buffer size = 11`，
SDK 头文件 `instru.h:364` 也是 `buffer size in 4 byte words`。
只要把 11 读成"字节"，就会自然推出"44B 装不下 256B → 应改 64"的错误结论。
已在 `psn_ipfix.h:32` 宏处补防回归注释。

### 12.5 独立复核 cint：全文没有 64

对 `cint_ipfix.c` 直接正则 `\b64\b|256\s*/\s*4|packet_copy_size` → **0 匹配**。
唯一的 `256` 是 `:457 context_conf.buffer2_start = 256`（SRAM bank 内 word 偏移）。
`buffer_size` 只来自 `cint_ipfix_basic_info.buffer_size = 11`。

另核实用户第四节其余疑点：

| 疑点 | 结论 |
|---|---|
| `value[1]=5` 是否写错采样类型/优先级 | 否。`field_map_cb.c:545-553` 中 value[1] 是 **sniff qualifier**，左移 `mirror_qualifier_offset`(JR2/Q2A=9) 后 OR 进 sniff code；cint 同为 5，是标准写法 |
| 自造 48B header 与 encap 内部头冲突 | 否。cint 自己逐字节构造同样的 48B（`cint_ipfix.c:335-410`）传给 `builder_conf.header_data`；`encap_create` 不写报文头 |
| 改 64 会怎样 | 有害：`ipfix_len=16+64*4=272`、UDP=280、IP=300 被写进静态 header（`:422/:143`），而真实 metadata 仅 44B；`RX_BUFFER_TH`/`BUFFER_END_ADDR` 也变 256B 与 44B 错位 |
| `thresh_time=2000` 兜底 | 合理，SDK 上限 4294ms；`TIMEOUT_NONE/MINIMAL` 是特例，2000 无需改 |
| Eventor RX 使能 | 已在 §11.5 落地失败日志 + dump 的 `rx_en` |

> 附带发现（非本问题根因）：cint 的 IPFIX **message length 字段是静态
> `0x0144=324`**（`cint_ipfix.c:354`，对应示例 `nof_samples=7`），
> `:426-429` 改的是 Observation Domain 而非 LENGTH；产品
> `psn_build_tx_header` 用 `16+buffer_size_thr*4` 动态计算，更严谨。
> 这不影响 `buffer_size=11` 的正确性。

### 12.6 结论

外部资料没有推翻 §11 的判断：**不改 buffer_size，`epmf-copy hit=0x0`
不是"预期行为"**。按 §11.6 优先级，先跑已落地的 A/B 3 逐值探针定案副本
真实 `TM_ACTION_TYPE` / 是否进 ctx10，再看 `rx_en` 与
`eventor_config: ... rv=0`；之后查 presel 17 对 Eventor 内部口的
context selection、以及 `interface_add` 缺 OUTPUT 映射。

---

## 13. 第 5 轮实测：A/B 3 探针定案 + 发现平台 ePMF presel 抢占

### 13.1 探针结果（决定性）

```
[ipfix] epmf-copy: entry=0x11f hit=0x0                      (StatSample=3)
[ipfix] epmf-wildcard(A/B2): entry=0x120 hit=0x0            ← 注意由 0x1 变 0x0
[ipfix] epmf-probe(A/B3): RepCopy=Forward(0) entry=0x121 hit=0x1
[ipfix] epmf-probe(A/B3): RepCopy=Snoop(1)   entry=0x122 hit=0x0
[ipfix] epmf-probe(A/B3): RepCopy=Mirror(2)  entry=0x123 hit=0x0
[ipfix] eventor_config: context+builder done rv=0 (id=0 hdr_len=48 thresh_size=11)
[ipfix] ... rx_en=1 buf_words=11 buf_bytes=44
```

**结论**：进入 `IPFIX_RX_ePMF`（ctx10）的报文，`RepCopy`（FTMH
`TM_ACTION_TYPE`）**全部是 Forward(0)**；没有任何报文带 1/2/3。
配合 `sample-path entry_hit=1/1`、`rx_en=1`、`eventor_config rv=0`、
`thresh_size=11`，可确认：采样侧、Eventor RX 使能、builder 配置、
buffer 参数 **全部正常**，唯一断点在 **副本没有被 ePMF 打 ACE 标记**。

**极易误读的一行**：`epmf-wildcard` 由前几轮的 `0x1` 变成 `0x0`，
**不是"ctx10 没流量了"**。原因：新增的 3 条 A/B3 探针（prio 2/3/4）
优先级高于通配 entry（prio 10），把原本命中通配的 `Forward(0)` 报文
截走了 —— 通配 entry 现在被 4 条带 qualifier 的 entry 完全覆盖，
必然恒 0。`Forward(0) hit=0x1` 才是"ctx10 有流量"的证据。

### 13.2 为什么副本的 TM_ACTION_TYPE 是 0（SDK 取证）

`mirror_dest_id=0x3c800001` 的 gport subtype（bits 25:22）= **2 =
STAT_SAMPLE**（`shared/gport.h:415-419`），说明 `mdest.flags` 里的
`BCM_MIRROR_DEST_IS_STAT_SAMPLE` **创建时确实生效**；读回
`flags=0x400` 只是 `bcm_mirror_destination_get` 不回填该 flag
（`mirror.c:933-948`、`mirror_profile.c:1050-1071`），不能作准。

`dnx_mirror_header_stamping_set`（`mirror_profile.c:1124-1164`）以
`(SNIF_COMMAND_ID=cmd_id, SNIF_TYPE=snif_type)` 为 key 写
`SNIF_SYSTEM_HEADER_TABLE.TM_ACTION_TYPE=STAT_SAMPLE(3)`。副本若按
别的 snif_type / 未被该 stamp 覆盖的 FTMH 到达 ePMF，硬件查到未配置的
默认行 → **TM_ACTION_TYPE=0**。三个具体可疑点：

1. **Jericho legacy system-header 模式**：`mirror_header.c:808,813-820,
   865-877` 的 switch 只有 SNOOP/MIRROR 分支，**没有 STATISTICAL_SAMPLE**，
   `tm_action_type` 保持初始 FORWARD。JR2 A0 默认 mode=1
   (`jr2_a0_data_headers.c:10605-10619`)，除非 soc property 改成 0。
2. `bcm_mirror_header_info_set(... EGRESS_ADD_ORIG_SYSTEM_HEADER)` 会保留
   原始 FTMH（`mirror_header.c:1121-1136`，"two system headers"）；本板
   `ipfix_v2=0` 跳过该调用，此条不适用。
3. `BCM_MIRROR_DEST_IS_STAT_SAMPLE` 与 `BCM_MIRROR_DEST_IS_TRAP` **同为
   `1U<<17`**（`include/bcm/mirror.h:94-100`），若别处复用该 bit 会误判类型。

另确认：JR2 A0 **没有**"ePMF 读不到 3"的设备级禁令——`RepCopy`
qualifier 实体存在（`jr2_a0_data_field_map.c:4526-4530` offset 1202
size 2），cint 在同样 `ipfix_v2=0` + 同样 flags 下就用 `StatSample(3)`；
J2C-only 限制只针对 **主动改写** 的 `bcmFieldActionRepCopy`，不是读侧。

### 13.3 ~~新发现：平台 ePMF presel 1 可能抢走副本（优先级最高）~~ 【第 6 轮已否证，见 §14】

`/ipran/router-driver/trunk/dnx_init/src/init/zydrv_psn_init.c:888-952`：

```c
912:  p_id.presel_id = 1;                       /* ePMF */
918:  p_data.qual_data[0].qual_type = bcmFieldQualifyPortClassPacketProcessing;
920:  p_data.qual_data[0].qual_value = 3;  mask 0x7;
923:  p_data.qual_data[1].qual_type = bcmFieldQualifyContextId;
935:  p_data.qual_data[1].qual_value = bcmFieldForwardContextMirrorOrSs;  /* app_type==2 */
942:  p_data.qual_data[1].qual_mask = 0x3F;
```

context 名 `TM_to_COE_ePMF_CTX`（`:901`）。DNX 的 CS 按 presel_id
从小到大取**第一个命中**（`diag_dnx_field_last.c:322-343` 遍历 TCAM_HIT
遇到第一个 hit 即 break），而 `presel 1 < IPFIX presel 17`。该 presel
明确匹配 `bcmFieldForwardContextMirrorOrSs`（镜像/统计采样），
**正好是 stat-sample 副本的转发上下文** → 副本很可能被选到
`TM_to_COE_ePMF_CTX`，**根本没进 ctx10**，于是 4 条值探针只看得到
普通业务 IPv4（Forward=0）。

> 这解释了一个长期矛盾：cint 的 `RepCopy=StatSample(3)` 是权威写法，
> 但本平台因额外的 ePMF presel 抢占，副本压根没被 IPFIX FG 处理。
> 若坐实，修复方向是**把 IPFIX_egress FG 也 attach 到平台那个 context**
> 或调整 presel 优先级（注意 `psn_ipfix_npu.c:225-229` 记的整机控制面
> 抢占风险，不可贸然改平台 presel）。

### 13.4 已落地的诊断（零风险，只读）

| 改动 | 作用 |
|---|---|
| 新增 `psn_npu_ipfix_epmf_presel_dump()`，挂 `debug ipfix all`(mask=0x20) | 回读 ePMF 全部 presel，打印 `presel/ctx/nqual/quals`，一眼看清 presel 1 是否占用、指向哪个 context |
| dump 的 mirror 行新增 `subtype=%u(...) cmd_id=%u is_stat_sample=%u` | 用 create 返回的 gport 判 SNIF_TYPE（真实值，不受 get 不回填影响） |
| 补 `bcm_field_presel_get` 的 `BCM_HIDE_DISPATCHABLE` 声明 | 兼容两种编译配置 |

### 13.5 下一步判据

1. `debug ipfix all` 看新增的 `=== ePMF presel (CS) ===`：
   - 若 **presel=1 有效**且指向非 ctx10 的 context → 抢占坐实。
     再用 `diag field last info stage=EPMF`（`diag_dnx_field_last.c:649-678`
     能直接读实际选中 context 与命中 presel ID）确认副本走哪条 CS。
   - 若只有 presel=17 → 副本进了 ctx10 但 FTMH 是 0，转 §13.2 的
     `SNIF_SYSTEM_HEADER_TABLE` DBAL dump（key `(cmd_id,2)` 的
     `TM_ACTION_TYPE/MASK` 是否 3）。
2. mirror 行的 `subtype=2(STAT_SAMPLE)` 若成立 → 排除"flags 没生效"，
   问题锁定在 stamping 查表 / context selection。
3. 若确认抢占，把 `IPFIX_egress` FG 也挂到 `TM_to_COE_ePMF_CTX`；
   若确认 `TM_ACTION_TYPE` 恒 0，可考虑 cint 在 JR2 上的官方替代：
   `bcmFieldActionForwardingAdditionalInfo`（FAI=7）+
   ePMF `bcmFieldQualifyForwardingAdditionalInfo`
   （`cint_field_outbound_mirror_save_iqm.c:212-218,554-561`），或
   `bcmFieldQualifyDstPortRaw`（16bit DST_SYS_PORT，无需转换）作判据。
   两者都要先确认副本实际走哪条 CS，不要盲改。

### 13.6 eth10 入向抓包佐证（第 5 轮附带）

用户贴出 `XGE312minor-group 1 source-port ingress.pcap`（eth10 RX）两张
Wireshark 截图。可确认：

| 观察 | 判读 |
|---|---|
| 帧长 **300 bytes on wire**、Ethernet II、`1.1.1.1 → 1.1.1.2` | 原始业务流本体；与 counters 的 eth10 `RX 256-511B ~30,003 pps` 对应 |
| `300 Unknown IP Protocol: CHAOS (16)` | IP protocol = 16，**裸 IP、无 TCP/UDP 层、无 L4 端口**；payload 是 `!"#$%...` 递增字节的仪表填充 |
| 相邻包 Time 差约 0.000033s | ≈ 30,000 pps，与 Rate 列吻合 |
| SMAC `ca:00:00:00:01:2x` / DMAC `da:00:00:00:01:01` | 仪表构造的本地管理 MAC，非 IPFIX 的 `02:00:00:00:00:40` |
| 无 `192.1.2.x`、无 UDP 4739、无 IPFIX v10 | **没有任何 IPFIX 导出报文**——此前只由"物理口无小包增量"间接推断，抓包给出直接证据 |

三点关联：

1. **这就是进入 ctx10、被 `RepCopy=Forward(0)` 探针命中的报文**。
   presel 17 是 `ForwardingType=Ip4, qual_mask=0`（全通配），IPv4 业务包
   必然进 ctx10，与 §13.1 的 `Forward(0) hit=0x1` 完全一致，形成闭环。
2. **FTMH / `TM_ACTION_TYPE` 是芯片内部系统头，抓包看不到**。
   因此该 pcap **不能**回答"副本的 TM_ACTION_TYPE 为什么是 0"，
   也不能证明副本是否进 ctx10；仍需 §13.4 的 ePMF presel 回读或
   `diag field last info stage=EPMF`。
3. **300B > `packet_copy_size=256`（crop_size）**：采样副本被裁剪到
   256B 是 mirror 侧的**预期设计**，不是丢包；再次印证 §11 的结论
   （256B 是裁剪长度，44B 是 ETPP 生成的 metadata，两者不同层）。

附带影响（低优先级）：业务流无 L4 端口，iPMF3 UDH
（`psn_ipmf3_udh_setup`，把原始 src/dst port 写 UDH）对这批包取不到端口；
但采样 FG（iPMF2）的 key 只有 `InPort`，不影响副本是否产生，只影响记录
里 L4 端口字段。若要验证 IPFIX 记录字段，建议换一条带 TCP/UDP 的流。

> 若想直接看到副本形态，可临时打开 A/B 1（mirror 目的切物理口 13）并在
> port 13 抓包；但出面板口通常会剥掉系统头，且该场景历史上有
> `EPNI_EtppDecAboveThInt` 中断风暴（encap 不匹配被 ETPP 丢弃），
> 因此优先级仍低于 presel 回读。

---

## 14. 第 6 轮：ePMF presel 回读——**抢占假说否证**，方向反转

### 14.1 实测回读（`debug ipfix all` 的 `=== ePMF presel (CS) ===`）

配置下发后的有效 presel：

```
presel=17  ctx=10 nqual=0                                     ← IPFIX 自己，全通配
presel=20  ctx=1  [PortClassPacketProcessing=3] [ContextIdRaw=0x1]
presel=21  ctx=2  [PortClassPacketProcessing=3] [ContextIdRaw=0x8]
presel=22  ctx=3  [PortClassPacketProcessing=3] [ContextIdRaw=0x13]
presel=25  ctx=9  nqual=4
presel=35  ctx=4  [ForwardingType=0x1]
presel=37  ctx=5  [ForwardingType=0x0/0x1]
presel=40  ctx=6  [ForwardingType=0x2]
presel=42  ctx=7  [ForwardingType=0x0/0x2]
presel=127 ctx=0  nqual=0                                     ← 默认 context
```

**关键：`presel=1` 根本不存在。** 平台的 `TM_to_COE` 用的是
presel 20/21/22（`bcmFieldQualifyPortClassPacketProcessing=880 val=3` +
`bcmFieldQualifyContextIdRaw=1149`），ID 全部 **大于** IPFIX 的 17。
`zydrv_psn_init.c:912` 里 `presel_id=1` 是源码写法，实际设备未生效
（该路径可能未被调用或已被平台重排）。

DNX CS 按 presel_id 从小到大取**第一个命中**（`diag_dnx_field_last.c:322-343`）。
因此 **IPFIX presel 17（nqual=0 全通配）优先于所有平台 presel**：
所有 ePMF 报文——包括 stat-sample 副本——都会先命中 17 进入 ctx10。

> **结论反转**：上一轮"平台 presel 1 把副本抢到别的 context"不成立；
> 恰恰相反，**IPFIX 的全通配 presel 17 抢占了平台所有 ePMF context**。
> 副本**确实进了 ctx10**，所以 `epmf-copy hit=0x0` 只能来自
> **`RepCopy` 值不匹配**，不是 context selection。这也解释了为何
> `Forward(0)` 探针能命中（业务 IPv4 也进 ctx10）。

### 14.2 另一个重要更正：配置前/配置后两次 dump 不能混用

本轮日志含两次 `debug_set mask=0x20`：

- **配置前**（`inited=1 active=0 encap=-1 port=0 ifs=0`）：presel 列表
  **没有 17**，`sample-path entry_hit=0/0 rv=-4`，全部 `hit=0x0 rv=-4`。
  这是 reboot 后未下发 IPFIX 的正常空状态，**不是故障证据**。
- **配置后**（`active=1 port=400 ifs=1`）：presel 17 已建，
  `sample-path 0/1 bmp0=0x0`、`epmf-probe Forward(0)=0x1`、
  Snoop/Mirror/StatSample 全 0。

注意配置后 `sample-path` 是 **0/1**（采样 FG entry 本次未命中），
而 `Forward(0)` 仍命中——说明进 ctx10 的是普通 IPv4 业务/控制面报文，
**这轮 dump 时没有采样副本经过**。因此本轮的探针 hit 只能证明
"ctx10 里有 Forward(0) 报文"，**不能**证明副本的 TM_ACTION_TYPE 是 0。

### 14.3 新确认：mirror 创建侧完全正确

```
mirror: dest=0x3c800001 ... gport=0x6c000190 copy=256 encap=1048577
        subtype=2(STAT_SAMPLE) cmd_id=1 is_stat_sample=1
```

`BCM_GPORT_MIRROR_SUBTYPE_GET` = 2 = STAT_SAMPLE、`SNIF_COMMAND_ID=1`。
这**直接证明** `mdest.flags` 里的 `BCM_MIRROR_DEST_IS_STAT_SAMPLE`
在创建时生效了（`shared/gport.h:415-419`、`mirror.c:125-137`）。
读回 `flags=0x400` 只是 `bcm_mirror_destination_get` 不回填该 flag，
不能作准。至此可排除"flags 没生效 / 写错 profile"这一类原因。

### 14.4 剩余根因候选（`TM_ACTION_TYPE` 为何没被 stamp 成 3）

`dnx_mirror_header_stamping_set`（`mirror_profile.c:1124-1164`）以
`(SNIF_COMMAND_ID=1, SNIF_TYPE=2)` 为 key 写
`SNIF_SYSTEM_HEADER_TABLE.TM_ACTION_TYPE = STAT_SAMPLE(3)`。
副本 FTMH 读不到 3 的可能：

1. **`system_headers_mode` 走到 legacy 路径**：`mirror_profile.c:1132-1139`
   在 `mode == system_headers_mode_jericho_get(unit)` 时选
   `SNIF_SYSTEM_HEADER_TABLE_LEGACY`；而 `mirror_header.c:808,813-820,
   865-877` 的 legacy 新 FTMH 模板构造里 `tm_action_type` 初始化为
   `FORWARD(0)`，switch **只有 SNOOP/MIRROR 分支、无 STATISTICAL_SAMPLE**。
   JR2 A0 默认 mode=1（Jericho2，`jr2_a0_data_headers.c:10605-10608`），
   但可由 soc property `system_headers_mode` 改写。
2. 硬件查表 key 的 `SNIF_TYPE` 与写入行不一致（按 MIRROR 触发查到
   `(1,0)` 默认行 → 0）。`snif_type` 由触发的 action 种类派生，
   `bcmFieldActionStatSampling` 与 `bcmFieldActionMirrorIngress` 映射到
   不同 DNX action（`field_map_data.c:1635/1706`）。
3. 产品把采样 FG 从 cint 的 **iPMF1 改到 iPMF2**（`ipfix_sample_stage=2`），
   而 `bcmFieldActionStatSampling` 在 `dnx_ipmf1_action_map:1706` 与
   `dnx_ipmf3_action_map:1864` 有映射；iPMF2 是否复用 iPMF1 表、
   以及该 action 在 iPMF2 是否真的产生 STAT_SAMPLE 类型副本，需实测。

### 14.5 已落地（lint 0 错误，只读）

| 改动 | 作用 |
|---|---|
| dump 新增 `sys_hdr_mode=%u (jericho=%u, jericho2=%u)` | 直接判断 §14.4 的第 1 条：若 mode=jericho(legacy)，即为 `TM_ACTION_TYPE=FORWARD(0)` 的成因 |
| 新增 `#include dnx_data_headers.h` | 支持上述读取（三个接口均在 `dnx_data_headers.h:6231/6250/6286`） |
| `=== ePMF presel (CS) ===` 回读（上一轮已加） | 本轮据此否证抢占假说 |

### 14.6 下一步（按优先级）

1. **`debug ipfix all` 看 `sys_hdr_mode`**：
   - `mode == jericho`（legacy）→ 命中 §14.4 第 1 条。修复方向**不是改全局
     `system_headers_mode`（会动整机系统头格式，风险极大）**，而是让
     mirror header 构造走非 legacy，或在 ePMF 改用不依赖 `TM_ACTION_TYPE`
     的判据。
   - `mode == jericho2`（默认 1）→ 排除 legacy，转查 §14.4 第 2/3 条：
     DBAL dump `SNIF_SYSTEM_HEADER_TABLE` key `(1,2)` 的
     `TM_ACTION_TYPE/MASK` 是否 3；以及 iPMF2 vs iPMF1 的采样动作差异
     （可用 `ipfix_sample_stage=1` 回退旧 iPMF1 路径做 A/B 对照）。
2. **改用不依赖 `TM_ACTION_TYPE` 的副本判据**（若 stamp 修不了）：
   - `bcmFieldQualifyDstPortRaw`（16bit `DST_SYS_PORT`，无转换）匹配副本
     FTMH 的 TM destination；value 需先由 `diag field last` 或探针读出
     实际编码（可能是 `(24<<16)|sys_port` 形式，见
     `dbal_init_field_types_field_types_encoding.c:38`）。
   - 或 cint 在 JR2 上的官方替代：iPMF 写
     `bcmFieldActionForwardingAdditionalInfo`(FAI=7)、ePMF 用
     `bcmFieldQualifyForwardingAdditionalInfo` 匹配
     （`cint_field_outbound_mirror_save_iqm.c:212-218/554-561`）。
3. **`diag field last info` 在本设备不可用**：
   日志 `Command:"field" is not supported for current device and/or
   configuration`，该 CLI 未编进当前镜像，不要依赖它读实际选中的
   context；改用上面已落地的 `bcm_field_presel_get` 回读 + dump。

### 14.7 附带发现（潜在平台风险，非本问题根因）

IPFIX presel 17 是 `nqual=0` 全通配且 ID 最小，**会抢占平台
presel 20/21/22/25/35/37/40/42 对应的所有 ePMF context**（含
`ContextIdRaw=0x1 = bcmFieldForwardContextMirrorOrSs` 的
`TM_to_COE_ePMF_CTX`）。这与 `psn_ipfix_npu.c:225-229` 记的历史
"presel 抢占所有 IPv4 导致整机控制面断"是同类风险。当前
`sample-path entry_hit=0/1` 未见异常，但后续若平台 ePMF 功能
（COE/ACL）出现副作用，应优先收窄 presel 17 的 qualifier
（例如加 `ForwardingType=Ip4` 且给有效 mask），而不是继续全通配。

---

## 15. 第 7 轮：打流稳定态复现 + 发现镜像未含最新诊断

### 15.1 数据缺口已补齐，结论更硬

本轮先 `show counters full`，再连续两次 `debug ipfix all`(mask=0x20)，
两次结果**完全一致**：

```
sample-path: fg=73 ctx=15 stage=12 entry_hit=1/1 bmp0=0x1 rv=0
epmf-copy(StatSample=3):        hit=0x0
epmf-wildcard(A/B2, prio=10):   hit=0x0
epmf-probe Forward(0):          hit=0x1
epmf-probe Snoop(1)/Mirror(2):  hit=0x0 / 0x0
mirror: subtype=2(STAT_SAMPLE) cmd_id=1 is_stat_sample=1
rx_en=1 buf_words=11 active=1
```

- `sample-path 1/1`（上一轮配置后是 `0/1`）→ **这次确实在打流**，
  补上了 §14.2 指出的"dump 时无采样副本经过"缺口；连续两次一致说明
  **稳定复现，不是采样时机问题**。
- `epmf-wildcard=0x0` 仍是预期：4 条带 qualifier 的探针/主 entry
  （prio 1/2/3/4）已覆盖 RepCopy 全部取值，prio=10 的通配必然恒 0。
- counters：eth10 `RX 30,000 pps` / eth9 `31,000 pps` / eth1 `1,000 pps`，
  双向对称的 256-511B 业务流；64B / 65-127B 帧只有个位数且 Rate≈0，
  `eth13/eth14 TX` 无增量 → **仍无任何 IPFIX 导出报文**，也无副本从物理口出来。

注意 `sample-path hit` 只表示采样 FG 的 TCAM entry 被查找命中（业务 IPv4
报文即可触发），**不等于 `StatSampling` 动作真的产生了副本**；副本产生
能力此前由 A/B1（切物理口 13 出现 ~300pps copy）佐证。

### 15.2 【阻塞点】`sys_hdr_mode` 行没出现 → 镜像未含上轮改动

上一轮（§14.5）已在 `mirror:` 行之后、`eventor_port` 行之前加了无条件打印：

```c
printf("[ipfix] sys_hdr_mode=%u (jericho=%u, jericho2=%u); ...");
```

但本轮两次 dump 的 `mirror:` 行后**直接是** `eventor_port=400 stats
UNAVAILABLE`，**没有 `sys_hdr_mode` 行**。而本轮日志里**有**
`=== ePMF presel (CS) ===` 与 `subtype/cmd_id/is_stat_sample`
（更早已部署的改动）——说明当前镜像是"含 presel 回读、不含
`sys_hdr_mode`"的中间版本，上一轮的改动**尚未编译部署**。

> 这解释了为何 §14.6 要求的第一个判据迟迟拿不到。**下一轮必须先重新
> 编译部署**（含 `sys_hdr_mode` 与本轮新增的 `dbg_mirror_port`），
> 否则再打多少次 dump 也看不到该值。

### 15.3 结论收敛

§14 已用 presel 回读排除 context selection 抢占（presel 17 全通配、
ID 最小，副本进 ctx10）。结合本轮稳定复现，剩余分歧只剩两条：

| 候选 | 含义 | 判据 |
|---|---|---|
| **(A)** 副本 FTMH `TM_ACTION_TYPE=0` | `dnx_mirror_header_stamping_set` 的 STAT_SAMPLE(3) 没落到副本 FTMH；legacy `system_headers_mode` 下 `mirror_header.c:808/813-820/865-877` 的 switch 只有 SNOOP/MIRROR 分支，模板保持 FORWARD(0) | **`sys_hdr_mode`** |
| **(B)** 副本不经 ePMF FG 查找 | Eventor 内部口专用通道；但 §14 的 presel 17 全通配与 cint ACE 链路均不支持此说 | A/B1 对照 |

(A) 是当前最可能的一条，而 `sys_hdr_mode` 正是**区分它的钥匙**。

### 15.4 本轮落地（lint 0 错误，只读）

dump 头部新增 `dbg_mirror_port=%u`（读 `ipfix_dbg_mirror_phys_port` 属性），
下一轮做 A/B1 对照时可直接从日志确认 A/B1 开关状态，避免"配置前/后、
A/B1 开/关"的日志混淆（§14.2 已吃过一次亏）。

### 15.5 下一轮操作（顺序不可颠倒）

1. **编译部署**含 `sys_hdr_mode` + `dbg_mirror_port` 的新镜像；
2. **reboot**（Eventor 不可逆），重新下发 template → export → sampler → interface；
3. **打流**（≥30k pps 持续），`debug ipfix all`；
4. 读新增两行：
   - `sys_hdr_mode`：
     - `== jericho`(legacy) → 命中 (A)，`TM_ACTION_TYPE` 模板保持 0。
       **不要改全局 `system_headers_mode`**（动整机系统头格式，风险极大）；
       改为让 mirror header 走非 legacy，或在 ePMF 改用不依赖
       `TM_ACTION_TYPE` 的判据（`DstPortRaw` / FAI=7，见 §14.6）。
     - `== jericho2`(默认 1) → 排除 legacy，转 DBAL dump
       `SNIF_SYSTEM_HEADER_TABLE` key `(cmd_id=1, snif_type=2)` 的
       `TM_ACTION_TYPE/MASK` 是否 3；并用 `ipfix_sample_stage=1`
       回退 iPMF1 做 A/B（验证 §14.4 第 3 条）。
   - `dbg_mirror_port`：确认是否处于 A/B1 状态。
5. 若 `sys_hdr_mode=jericho2` 且 stamp 正常，用 **A/B1**
   （`ipfix_dbg_mirror_phys_port=13` + config save + reboot）验证 (B)：
   A/B1 下若 `Snoop/Mirror/StatSample` 探针出现命中，说明副本走
   常规 egress pipeline 且带相应 `TM_ACTION_TYPE`，Eventor 目的口
   路径另有差异；若 A/B1 与默认态四值探针结果完全一致，则偏向 (B)。

---

## 16. 第 8 轮：sys_hdr_mode=jericho2 排除 legacy + ePMF 匹配放宽定案

### 16.1 决定性结果：sys_hdr_mode=jericho2，legacy 假说（A）排除

本轮部署了含 `sys_hdr_mode` 的新镜像，dump 中出现：

```
[ipfix] sys_hdr_mode=1 (jericho=0, jericho2=1); expect jericho2 for TM_ACTION_TYPE=3 stamp
```

`dnx_data_headers.system_headers.system_headers_mode_get(unit)=1` =
`system_headers_mode_jericho2`，**不是 jericho(legacy)**。据此
§14.4 第 1 条（legacy 下 `mirror_header.c` 的 switch 无 STATISTICAL_SAMPLE
分支、模板保持 FORWARD(0)）**直接排除**。stamp 走现代
`SNIF_SYSTEM_HEADER_TABLE`，理论上应能写出 `TM_ACTION_TYPE=3`。

### 16.2 采样阶段：iPMF2 是当前路径，iPMF1 是回退（key 池紧张但可腾出）

`ipfix_sample_stage` 默认 2（iPMF2），设 1 回退 iPMF1。`psn_npu_ipfix_sample_field`
注释（原 :1958-1966）写：**平台 iPMF1 ctx15 的 A/B/C/D 四个 TCAM key 现被
signalling_group + ipv4_group 占满**——这是**紧张项，不是死路**：
平台侧可以腾出 key 空间（如让 signalling/ipv4 这两组让出一条 key）。
**不要写死"iPMF1 不可用"**：cint 官方就走 iPMF1，若 iPMF2 路径持续验证不行，
iPMF1 是正式的回退方案去争取，§14.4 第 3 条（iPMF1 vs iPMF2 差异）在本板
**可争取，但需先解决 ctx15 的 key 池**。当前先把 iPMF2 的 relaxed-match 验证完。

### 16.3 关键判读陷阱：ePMF TCAM hit 计数器不可靠

本轮 `Forward(0)=0x1`、`Mirror(2)=0x1`，但业务流 30,000 pps 全是
Forward(0) 进 ctx10——计数器却只累计 1。说明 **ePMF 命中计数器基本
不参与累计 / 或 read+flush 窗口极短**，故探针 hit 数值**不能定量判读**
副本类型。

唯一相对可靠的是 `epmf-copy(StatSample=3)` **长期恒 0x0**（跨第 6/7/8 轮）：
说明副本**确实不是 StatSample(3)**。结合 sys_hdr_mode=jericho2，这指向
iPMF2 StatSampling 产生的副本，其 FTMH `TM_ACTION_TYPE` 在 jericho2 上
未被 stamp 成 3，而是落到 **Mirror(2)** 或保持 **Forward(0)**。

### 16.4 已落地：ePMF 匹配放宽（mask=2/value=2），一次定案

把主 ePMF entry（`psn_egress_field`）从精确匹配 `StatSample(3), mask=3`
改为 `value=bcmFieldRepCopyTypeMirror(2), mask=2`：

- `mask=2 (0b10), value=2 (0b10)` → 命中 `RepCopy ∈ {Mirror(2), StatSample(3)}`，
  **排除 Forward(0) 与 Snoop(1)**；
- 业务流是 Forward(0)（pcap 已确认 `1.1.1.1→1.1.1.2` 裸 IPv4 无 L4），
  不会被误匹配；
- dump 标签同步改为 `epmf-copy(RepCopy 2|3)`。

**判定**：
- 若 collector 收到 IPFIX 报文 → 副本是 2 或 3，ePMF 打 ACE 成功，问题
  闭环（若还想确认是 2 还是 3，看 `epmf-probe Mirror(2)` 与
  `epmf-copy` 哪条 hit）；
- 若仍不导出 → 副本是 **Forward(0)**（iPMF2 未 stamp 到任何副本类型），
  下一步改用 `bcmFieldQualifyDstPortRaw`（16bit `DST_SYS_PORT`，无需转换）
  匹配副本 TM destination=Eventor 400，或用 cint 官方替代
  `bcmFieldActionForwardingAdditionalInfo`(FAI=7) + ePMF 同名 qualifier。

### 16.5 下一步（顺序）

1. 编译部署（含本改动）→ reboot（Eventor 不可逆）→ 重新下发
   template→export→sampler→interface；
2. 打流 ≥30k pps，`debug ipfix all` 确认 `epmf-copy(RepCopy 2|3)` 与
   `epmf-probe Mirror(2)` 是否命中；
3. **在 collector `tcpdump -i any udp port 4739` 看是否有 IPFIX 报文**
   （功能判据比 hit 计数器可靠）；
4. 若导出恢复 → 收尾；若未恢复 → 转 `DstPortRaw` / FAI=7 判据
   （§14.6），并排查 `SNIF_SYSTEM_HEADER_TABLE` key `(cmd_id=1, snif_type=2)`
   的 `TM_ACTION_TYPE` 实际值（若 CLI 支持 DBAL dump）。
5. 若 DstPortRaw / FAI=7 仍无解，**回退 iPMF1**（平台腾出 ctx15 的 TCAM key
   空间后设 `ipfix_sample_stage=1`，走 cint 官方路径做对比验证）。

---

## 17. 第 9 轮：端口计数器铁证导出为 0 + 改用 FAI=7 绕过 stamp

### 17.1 端口计数器（铁证）

`show counters full` 给出可靠结论：

- **导出物理口 eth13/eth14 几乎为零**：eth13 `TX all=14`(1136B)、eth14 `TX all=3`(300B)，rate 全 0。
  → **IPFIX 导出彻底没发生**，不依赖不可靠的 TCAM hit 计数器。
- 业务口 eth9 RX 31,000 pps、eth10 RX 30,000 pps：受监控流量正常注入。
- Eventor 400 计数器 `Feature unavailable`，副本是否到 Eventor 从端口看不出；
  但 eth13/14 零导出说明 Eventor→builder→export 链无产出。

### 17.2 RepCopy 路径走到头

本轮把 ePMF 匹配放宽到 `mask=2/value=2`（命中 Mirror(2)|StatSample(3)）后，
导出依旧为 0；dump 仍 `epmf-copy(2|3)=0x0`、`Mirror(2)=0x0`、`Snoop(1)=0x0`。
结合此前 `StatSample(3)` 跨第 6/7/8 轮恒 0x0，可断定副本到达 ePMF 时
RepCopy **既不是 3、也不是 2、也不是 1**。hit 计数器虽不可靠（wildcard=0x0
而业务 61k pps），但**功能性结论成立**：RepCopy 匹配彻底失败，
iPMF2 StatSampling 副本的 FTMH `TM_ACTION_TYPE` 未被 stamp 成任何副本类型
（实质是 Forward(0)）。→ 必须改用不依赖 stamp 的判据。

### 17.3 已落地：FAI=7 方案（彻底绕过 TM_ACTION_TYPE stamp）

按用户决策，采用 cint 官方机制 `ForwardingAdditionalInfo`：

- **iPMF2 采样 FG / entry**：新增动作 `bcmFieldActionForwardingAdditionalInfo=7`
  （`PSN_NS_IPFIX_FAI_VAL=7`）。采样副本被写 FAI=7，业务流 FAI=0（平台未占用 7）。
  动作数 +1（含可选 container 后最多 3 个；同文件 TX FG 已用 4 个动作，安全）。
- **ePMF FG**：新增 qualifier `bcmFieldQualifyForwardingAdditionalInfo`
  （保留 `RepCopy` 供 A/B 探针），attach 的 `key_info` 增加该 qualifier 的
  `MetaData` 映射（FAI 出自 FTMH）。
- **ePMF 主 entry**：改为匹配 `ForwardingAdditionalInfo==7`，mask 由
  `bcm_field_qualifier_info_get` **运行时查位宽**填（fallback 0xFF），兼容 3bit/更宽。
  副本命中即打 `AceEntryId` → ETPP 生成 EVPCK 头 → Eventor 收 metadata。
- dump 标签同步改为 `epmf-copy(FAI=7)`。

### 17.4 风险与验证

- **风险**：FAI=7 同时写在原始业务包上；若本平台 FAI 触发有害 ETPP 编辑
  会破坏业务流。cint 官方也如此写（参考实现应无害），但需**观察业务是否异常**。
- **验证（功能判据，可靠）**：编译部署 → reboot（Eventor 不可逆）→ 重下发
  template→export→sampler→interface → 打流 ≥30k pps →
  1) `show counters full` 看 eth13/eth14 `TX all packets` 是否增长；
  2) collector `tcpdump -i any udp port 4739` 是否收到 IPFIX 报文；
  3) `debug ipfix all` 看 `epmf-copy(FAI=7)` 是否命中（计数器不可靠，仅辅助）。
- 若 FAI 生效 → 导出恢复，闭环；若仍无导出 → FAI 未传播到副本 →
  回退 iPMF1（腾出 ctx15 key 后 `ipfix_sample_stage=1`，cint 官方路径）
  或改用 `DstPortRaw`（16bit `DST_SYS_PORT`，匹配副本目的 Eventor）。

---

## 18. 第 10 轮：FAI 落地实测——FAI 命中，但导出仍 0，问题转移到下游

### 18.1 实测结果（reboot 重下发后）

`debug ipfix all` 关键行：

```
[ipfix] epmf-copy(FAI=7): entry=0x11f hit=0x1   <- 对比上一轮 RepCopy 2|3 的 0x0
[ipfix] epmf-wildcard(A/B2): entry=0x120 hit=0x0  <- prio=10 全通配, 被 prio=1 拦截, 真不命中
[ipfix] epmf-probe(A/B3): RepCopy=Forward(0) hit=0x1  <- 业务真命中
[ipfix] export-route: keep platform host intf=0x20018f9e hw_vrf=4095
[ipfix]   eventor_port=400 ... rx_en=1 ... in_rif=4000
[ipfix] mirror: ... subtype=2(STAT_SAMPLE) cmd_id=1 is_stat_sample=1
```

端口计数器（导出源口 `ifport=9`=eth9，非 eth13/14）：eth13/14 仍为启动噪声
（TX all=12/3, rate=0）；eth9 TX 全为 256-511B 业务帧，**无额外 IPFIX 小帧**。
→ **导出彻底没发生**（功能判据，确定）。

### 18.2 hit 计数器真相：是"是否命中过"的布尔式，非累计

关键洞察：`epmf-wildcard` 是 `prio=10` 全通配 entry，理论上应匹配每个进
ctx10 的报文（每秒数万），却显示 `0x0`。原因是 **DNX priority 数值越小越
优先**：主 entry(FAI=7,prio=1) 与 probe Forward(0,prio=1) 覆盖了所有报文，
wildcard(prio=10) 永远被拦截 → `0x0` 是**真不命中**。
而 `Forward(0)=0x1` 对应业务 30k+30k pps **真命中**。故 hit 计数器对"真实
命中"只显示 `0x1`（布尔式，不累计）。

由此，`RepCopy 2|3`(真没命中)→`0x0`、`FAI=7`(预期命中)→`0x1`、
`Forward(0)`(真命中)→`0x1` 方向一致 → **FAI=7 很可能真命中**：iPMF2 采样
entry 写的 FAI=7 成功传播到了 stat-sample 副本。

### 18.3 红旗排除（非根因）

- `export-route: fec=0 ... host=0x00000000` + `l3_intf_find_vlan: Entry not found`：
  实际 setup 走的是 `keep platform host intf=0x20018f9e`（平台已有 192.1.2.1
  的 /32 host 路由，可达）；`fec=0` 是 `debug ipfix all` 的二次查询走了
  `l3_route_find`（而非成功的 `l3_host_find`）未命中，属 dump 假值，不影响
  真实转发。`l3_intf_find_vlan` 失败因 Eventor `in_rif=4000` 是非 vlan-based
  RIF，正常现象。
- ACE 配置正确：`lEgressAceEntry` 指向 `bcmFieldAceContextIpfixRx` ACE；
  `IPFIX_RX rx_en=1` 已使能。

### 18.4 结论：问题已从 ePMF 匹配（上游）转移到 ACE→Eventor→导出（下游）

上游（FAI 匹配 + 打 IpfixRx ACE）大概率已通；现在卡在
**ePMF 打完 ACE → ETPP 生成 EVPCK → Eventor 收 metadata → builder 生成导出**。

### 18.5 下一步诊断（按价值排序）

- **(A) 查 Eventor builder / metadata 接收计数（最快、无损、一行命令）**：
  - builder/metadata 计数 = 0 → EVPCK 没到 Eventor（ETPP 没生成 EVPCK，或
    ACE 没真正生效）；
  - 计数 > 0 但导出仍 0 → builder 没生成导出报文（builder/模板/导出目的配置）。
- **(B) 若无 Eventor 诊断能力，ePMF 主 entry 改 `bcmFieldQualifyDstPortRaw`**：
  匹配副本目的地 = Eventor 的 16bit `DST_SYS_PORT`（运行时 `bcm_stk_gport_sysport_get`
  取，启动日志已验证该 API 可用），**不依赖 FAI 传播**，是可同时用于二分与终态的
  判定：导出发生→此前 FAI 未传播到副本（DstPortRaw 即终态）；仍 0→确证下游断。
- iPMF1 仍挂为最终回退（腾 ctx15 key 后 `ipfix_sample_stage=1`，cint 官方路径）。

---

## 19. 第 11 轮：FAI 方案把业务搞断了——确诊根因，FAI 废弃

### 19.1 现象：配置 IPFIX 后业务断网

FAI=7 落地（reboot 重下发）后，用户实测"配置ipfix把业务搞断了"。

### 19.2 counters 铁证：转发路径被 FAI 扰动

对比"业务正常"的 RepCopy 方案与"FAI 方案"：

- **正常（RepCopy 方案）**：`eth10 TX rate=0`（eth10 只入不转，由 eth9 转发出向，
  eth9 TX 30k pps ≈ eth10 RX 30k pps）。
- **FAI 方案（断）**：`eth10 TX rate` 出现 **29,975 / 30,000 pps**（eth10 异常开始转发），
  且**不稳定**（有的采样周期 0、有的 30k）→ 转发路径错乱。

### 19.3 根因：FAI=7 污染原始业务包（非仅副本）

`bcmFieldActionForwardingAdditionalInfo=7` 写在 iPMF2 采样 entry 上，该 entry 匹配
受监控入向**所有**业务流。FAI 动作作用于**原始业务包**（StatSampling 副本只是拷贝，
FAI 字段写在原始包上）。原始包带 FAI=7 进 egress，被 ePMF 主 entry 匹配并打
`IpfixRx ACE` → **原始业务包被当成 IPFIX 副本去 Eventor 收 metadata、而非正常转发** → 断网。

这正是第 9 轮落地时警告过的"FAI 写在原始业务包上的风险"，现已证实。

### 19.4 FAI 方案废弃

**FAI 无法只对副本标记**——它必然污染原始包。cint 官方用 FAI 不伤业务，是因为其
平台 ETPP 对 `IpfixRx ACE` 的处理是"原始包正常转发 + 额外生成 EVPCK"；本平台对该
ACE 的处理会把原始包当副本吞掉/错转，故 FAI 在本平台不可用。

### 19.5 紧急恢复

业务断是 ePMF 打了 ACE 所致，删配置即恢复：
- CLI `undo ipfix interface` / `undo ipfix sampler`（或对应删除 interface/sampler 的
  反操作）删除 ePMF 主 entry + iPMF2 采样 entry；
- 原始包不再带 FAI=7 且无 ACE 动作 → 转发恢复正常，**不需 reboot**
  （Eventor 硬件残留 mirror profile 重启才清，但不影响业务转发）。

### 19.6 修正方向（终态）：DstPortRaw 匹配副本，不伤业务

- **ePMF 主 entry 改用 `bcmFieldQualifyDstPortRaw`**：匹配副本目的地 =
  Eventor 的 16bit `DST_SYS_PORT`。副本目的地=Eventor，原始包目的地=正常出端口 →
  **只对副本打 ACE，原始包不匹配 → 业务不伤**。
- **移除 iPMF2 的 FAI 动作**（消除污染源）。
- Eventor sys port 用 `bcm_stk_gport_sysport_get` 运行时取（启动日志验证该 API 可用；
  mirror dest gport=0x6c000190 低位 0x190=400 很可能即 sys port 值），代码内打印确认。
- iPMF1 仍挂为最终回退（腾 ctx15 key 后 `ipfix_sample_stage=1`）。

---

## 20. 最终根因确诊（对照 cint）+ 回退 iPMF1 方案

### 20.1 各方案失败总结

| 方案 | 现象 | 失败根因 |
|---|---|---|
| iPMF2 + `RepCopy=StatSample`(原始) | ePMF 不命中, 导出 0 | iPMF2 路径 stat-sample 副本 egress `RepCopy` 字段 ≠ StatSample(3), 标准匹配恒失效 |
| iPMF2 + `RepCopy 2\|3` 探针 | `hit=0x0` | 同上, 副本 RepCopy 不在 {2,3} |
| iPMF2 + `FAI=7` | "命中"0x1 但导出 0, **业务断** | FAI 污染原始包; 且 FAI 标的是原始包非副本, Eventor 仍收不到合法 metadata |

### 20.2 根因最终确诊（对照 cint 文档 §4.9/4.10）

cint 官方 ePMF 用 **`bcmFieldQualifyRepCopy = bcmFieldRepCopyTypeStatSample(=3)`、`mask=3`** 作为识别 IPFIX 副本的唯一判据（代码注释 `psn_ipfix_npu.c:3456` 也写 "StatSample(3)"）。

本平台实测：iPMF2 路径产生的 stat-sample 副本，其 egress `RepCopy` 字段值既非 2(Mirror) 也非 3(StatSample) → ePMF 标准匹配恒 `0x0` → 副本没打 `IpfixRx ACE` → Eventor 不解析为 IPFIX → 导出恒 0。

FAI 方案 "命中 0x1" 是**假象**：`ForwardingAdditionalInfo=7` 写在 iPMF2 采样 entry 上，作用于**所有受监控入向原始业务包**（非仅副本），ePMF 命中原始包+副本 → 原始包被打 `IpfixRx ACE` → 转发错乱（`eth10 TX` 从 0 飙 30k pps 抖动）→ 业务断。FAI 无法"只标副本"，废弃。

**统一结论**：本平台 IPFIX 必须走 **iPMF1** 采样路径（cint 官方）。cint 在 iPMF1 写 `StatSampling`，副本 `RepCopy` 才是标准 `StatSample(3)`，ePMF 才能匹配且**不伤原始包**。

### 20.3 cint 官方 iPMF1 方案要点（文档 §4.2/4.3/4.9/4.10）

- **iPMF1 采样 FG `ipfix_rx_fg`**：`TCAM` + `MSB_RESULT_ALIGN`；**4 quals**：`LayerRecordType`、`Fwd_plus_1_layer_t`(自定义 5bit)、`PacketLengthRangeCheck`(range 0..144)、`InPort`；**2 actions**：`StatSampling`(gport=mirror_dest,5)、`container-1b`(=1)。
- **采样 entry**：`priority=200`，匹配 Eth→Ip4 转发层 + 长度 0..144 + `InPort=业务口`。另加 `priority=199`、`InPort=eventor_port`、`0 action` 空 entry **防导出包二次采样**。
- **ePMF**：FG 1 qual `RepCopy` + 1 action `AceEntryId`；entry `RepCopy=StatSample(3), mask=3` → `AceContextValue=IpfixRx`；presel 6 全命中 IPv4。
- **ipfix_v2 分支**：`=1` 走 `appl_dnx_field_flow_id_init`(flow_id)；`=0` 走 iPMF3 UDH 复制 L4 src/dst port 到 UDH（metadata 的 L4 字段来源）。

### 20.4 回退 iPMF1 的 ctx15 四个 TCAM key 方案

**前提**：`soc_property ipfix_sample_stage=1`（代码 `psn_ipfix_npu.c:1972` 已支持，默认 2）——采样 FG 从 iPMF2 移回 iPMF1。

**腾 key（复用 ctx15 方案，推荐）**：
- iPMF1 ctx15（平台 "ipv4" context id=15）的 A/B/C/D 4 个 TCAM key 被 `signalling_group(fg24)` + `ipv4_group(fg36)` 占满（`psn_ipfix_npu.c:74`）。
- 需让 signalling/ipv4 精简/合并让出 **4 个槽位**，使 cint 的 `ipfix_rx_fg`(4 quals) 能 `group_context_attach` 到 ctx15。
- 复用 ctx15 的优点：**不写 presel**，避免抢占平台 context selection（否则 presel15 会抢所有 IPv4 包导致整机控制面断，见 `:1989`）。

**备选（cint 原版，新建 context）**：新建 `IPFIX_RX_iPMF1` context（动态 id，不复用 15）+ 动态**空闲** presel id（非 15/51，选 `ForwardingType=Ip4`）→ 无需腾 key，但要写 presel（风险稍高但可控）。

**ePMF 恢复**（移除 FAI，回到 cint）：
- 移除 `bcmFieldQualifyForwardingAdditionalInfo`，恢复 `bcmFieldQualifyRepCopy=bcmFieldRepCopyTypeStatSample(3), mask=3` + `bcmFieldActionAceEntryId=lEgressAceEntry`。
- ACE 保持 `AceContextValue=bcmFieldAceContextIpfixRx`；presel 6 全命中。

**Eventor / 导出路由不变**（已验证 `host=0x20018f9e` 可达、ACE/export 配置正确）。

**预期验证点**：
1. iPMF1 采样 entry 命中（stat-sample 计数 / 入向）；
2. ePMF `RepCopy=StatSample(3)` 命中（对比 iPMF2 下 0x0 → iPMF1 下应变 0x1）；
3. **业务不伤**（FAI 已移除）；
4. 导出计数增长（eth9 多出 IPFIX 小帧 / builder 计数）。

---

## 附：关键资源 ID 对应

| 资源 | ID | stage / ctx | 说明 |
|------|-----|-------------|------|
| 采样 FG | fg=73 `"ipfix_rx_fg"` | iPMF2 / ctx15（reuse ipv4） | StatSampling + Container，命中 ✓ |
| iPMF2 采样 entry | 0x11e | iPMF2 ctx15 | `sample-path entry_hit=1/1` |
| iPMF2 排除 entry | prio 199 | iPMF2 ctx15 | `InPort=400, mask=0xFFFFFFFF`, 0 action（cint 范式） |
| 出向 FG | `"IPFIX_egress"` | ePMF / ctx10 | key = `RepCopy`（已恢复） |
| RepCopy 匹配 entry | 0x11f | ePMF ctx10 | `StatSample(3), mask=3` + `AceEntryId`（cint 权威值，已恢复） |
| 通配 entry (A/B2) | 0x120 | ePMF ctx10 | prio=10，无 action；hit 仅证明 ctx10 有流量 |
| RepCopy 值探针 (A/B3) | 动态 3 条 | ePMF ctx10 | prio 2/3/4，匹配 0/1/2，无 action，只读 hit |
| mirror 目的 | gport=0x6c000190 (Eventor 400) | — | `IS_STAT_SAMPLE \| TUNNEL_WITH_ENCAP_ID`，rate 1/100 |
| Eventor 入口 in-RIF | 4000（myMac 02:00:00:00:00:40） | — | **导出报文 IPFIX_TX 用**，非采样副本 |
| 导出路由 | `keep platform host intf=0x20018f9e` | — | 复用平台 collector /32 host + FEC |
| 采样接口 | ifindex=134222018 sysport=10 | — | dir=1（入向） |
| 导出 | dst=192.1.2.1:4739 src=192.1.2.2 ifport=9 | — | template=20 |
