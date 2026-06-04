"""通用工具：HTTP 缓存头、ISO 时间、时长格式化。"""
from datetime import datetime


def no_cache(resp):
    """给 Flask Response 加禁用浏览器缓存的头，方便前端迭代。"""
    resp.headers['Cache-Control'] = 'no-store, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    return resp


def parse_iso(s):
    """ISO-8601 字符串（含 'Z' 或带时区）→ datetime；解析不了返回 None。"""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00'))
    except Exception:
        return None


def fmt_ms(ms):
    """毫秒数 → 人友好字符串：0ms / 12ms / 1.2s / 3.4min。"""
    if not ms:
        return '0ms'
    if ms < 1000:
        return f'{ms:.0f}ms'
    if ms < 60000:
        return f'{ms/1000:.1f}s'
    return f'{ms/60000:.1f}min'


def fmt_duration(sec):
    """秒数 → 中文人友好时长：12秒 / 5分钟 / 2小时30分 / 5天3小时。

    用于会话已运行时长、worker 下次启动等待、最近活跃间隔等场景。
    """
    sec = int(sec)
    if sec < 60:
        return f'{sec}秒'
    if sec < 3600:
        return f'{sec // 60}分钟'
    if sec < 86400:
        return f'{sec // 3600}小时{(sec % 3600) // 60}分'
    return f'{sec // 86400}天{(sec % 86400) // 3600}小时'
