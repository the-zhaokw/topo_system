"""
时间处理工具模块
提供时区相关的工具函数
"""
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# 中国时区
CHINA_TZ = ZoneInfo('Asia/Shanghai')


def now_china():
    """
    获取中国时区(UTC+8)的当前时间
    
    Returns:
        datetime: 中国时区的当前时间
    """
    return datetime.now(CHINA_TZ)


def utcnow():
    """
    获取中国时区当前时间（兼容原有 utcnow 用法）
    
    Returns:
        datetime: 中国时区的当前时间
    """
    return datetime.now(CHINA_TZ)


def naive_now():
    """返回去掉时区信息的北京时间，作为数据库 DateTime 列的统一写入格式。

    数据库（SQLite/MySQL DateTime）不保存时区，项目内统一以北京时间 naive
    datetime 落库；JSON 序列化时再按北京时间解释并转为 UTC 输出。
    """
    return datetime.now(CHINA_TZ).replace(tzinfo=None)


def sync_time_to_china():
    """
    同步时间到中国时区 (UTC+8)
    记录当前时间到日志
    """
    try:
        current_time = now_china()
        logging.info(f"时间已同步到中国时区 (UTC+8)，当前时间: {current_time.strftime('%Y-%m-%d %H:%M:%S')}")
    except Exception as e:
        logging.warning(f"时间同步设置失败: {e}")


def format_datetime(dt, fmt='%Y-%m-%d %H:%M:%S'):
    """
    格式化日期时间
    
    Args:
        dt: datetime对象
        fmt: 格式化字符串
        
    Returns:
        str: 格式化后的时间字符串
    """
    if dt is None:
        return None
    return dt.strftime(fmt)


def parse_datetime(date_string, fmt='%Y-%m-%d %H:%M:%S'):
    """
    解析日期时间字符串

    Args:
        date_string: 时间字符串
        fmt: 格式化字符串

    Returns:
        datetime: 解析后的datetime对象
    """
    if not date_string:
        return None
    return datetime.strptime(date_string, fmt)


def parse_iso_date(date_string):
    """
    解析 ISO 8601 日期时间字符串（兼容前端 el-date-picker 序列化结果）

    支持形如：
      - 2026-09-25
      - 2026-09-25 10:00:00
      - 2026-09-25T10:00:00
      - 2026-09-25T10:00:00.000Z

    Args:
        date_string: ISO 时间字符串

    Returns:
        datetime: 去掉时区信息的 naive datetime（按本地时间落库）；入参为空时返回 None
    """
    if not date_string:
        return None
    if isinstance(date_string, datetime):
        dt = date_string
        return dt.replace(tzinfo=None) if dt.tzinfo else dt

    s = str(date_string).strip()
    # 末尾 Z 表示 UTC，fromisoformat 不支持，先替换为 +00:00
    if s.endswith('Z'):
        s = s[:-1] + '+00:00'
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        # 兜底：仅日期或常见格式
        for fmt in ('%Y-%m-%d', '%Y/%m/%d', '%Y-%m-%d %H:%M:%S', '%Y/%m/%d %H:%M:%S'):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                continue
        else:
            raise ValueError(f'无法解析日期时间字符串: {date_string}')

    if dt.tzinfo is not None:
        # 统一转换为北京时间后再去掉时区信息落库
        dt = dt.astimezone(CHINA_TZ).replace(tzinfo=None)
    return dt


def to_utc_iso(dt):
    """将时间统一输出为 UTC ISO 字符串（naive 按北京时间解释）。"""
    if dt is None:
        return None
    if not isinstance(dt, datetime):
        # 纯日期（Date 列）无时区概念，原样输出
        return dt.isoformat() if hasattr(dt, 'isoformat') else str(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CHINA_TZ)
    return dt.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')


# 初始化时区
sync_time_to_china()
