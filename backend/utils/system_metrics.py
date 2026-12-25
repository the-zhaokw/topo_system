# -*- coding: utf-8 -*-
"""系统指标采样工具。

将 HTTP 请求内的阻塞式 CPU 采样（psutil.cpu_percent(interval=1) 每次阻塞 1 秒）
改为非阻塞采样 + 1 秒短时缓存：
- 单次请求不再 sleep，监控/性能接口从 1~2 秒降至毫秒级；
- 统计口径保持一致（返回总使用率与各核使用率）；
- 缓存 TTL 内多次调用共享同一次采样，避免相互干扰。
"""
import time

import psutil

_CACHE_TTL = 1.0
_cache = {'ts': 0.0, 'total': 0.0, 'per_cpu': []}


def _sample():
    now = time.monotonic()
    if now - _cache['ts'] >= _CACHE_TTL or not _cache['per_cpu']:
        per_cpu = psutil.cpu_percent(interval=None, percpu=True)
        _cache['total'] = round(sum(per_cpu) / len(per_cpu), 1) if per_cpu else 0.0
        _cache['per_cpu'] = per_cpu
        _cache['ts'] = now
    return _cache['total'], list(_cache['per_cpu'])


# 建立初始采样基准，避免首次业务调用返回 0
try:
    psutil.cpu_percent(interval=None, percpu=True)
except Exception:
    pass


def cpu_usage_percent():
    """返回系统 CPU 总使用率（百分比）。"""
    return _sample()[0]


def cpu_usage_detail():
    """返回 {'percent': float, 'per_cpu': list[float]}。"""
    total, per_cpu = _sample()
    return {'percent': total, 'per_cpu': per_cpu}
