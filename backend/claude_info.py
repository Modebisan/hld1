"""读取本机 Claude / claude-flow 状态的 4 个端点。

- `/api/claude/agents`    — 扫描 ~/.claude/agents/*/*.md 的 agent 定义（缓存 30s）
- `/api/claude/workers`   — 读 ~/.claude-flow/daemon-state.json 的后台 worker 状态
- `/api/claude/sessions`  — 读 ~/.claude/sessions/<pid>.json 注册表，列出活跃会话
- `/api/claude/processes` — ps / tasklist 数 claude 相关进程总数
"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

from flask import Blueprint, jsonify

from config import CLAUDE_HOME, CLAUDE_FLOW_HOME
from utils import fmt_duration


claude_bp = Blueprint('claude', __name__)


# === Agent 目录扫描 ===

_agents_cache = {'data': None, 'ts': 0}
_AGENTS_TTL = 30   # 秒


def _parse_frontmatter(text):
    """简单解析 .md 文件开头的 YAML frontmatter，返回 dict。"""
    if not text.startswith('---'):
        return {}
    end = text.find('\n---', 3)
    if end == -1:
        return {}
    block = text[3:end]
    out = {}
    for line in block.splitlines():
        m = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*(.*)$', line)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if val.startswith('"') and val.endswith('"'):
            val = val[1:-1]
        elif val.startswith("'") and val.endswith("'"):
            val = val[1:-1]
        if val:
            out[key] = val
    return out


def _scan_agents():
    """扫描 ~/.claude/agents/<category>/*.md，返回分类列表。"""
    agents_dir = CLAUDE_HOME / 'agents'
    if not agents_dir.is_dir():
        return {'available': False, 'categories': [], 'total': 0}

    categories = []
    total = 0
    for cat_dir in sorted(p for p in agents_dir.iterdir() if p.is_dir()):
        agents = []
        for md in sorted(cat_dir.glob('*.md')):
            try:
                text = md.read_text(encoding='utf-8', errors='replace')[:2000]
                meta = _parse_frontmatter(text)
            except Exception:
                meta = {}
            agents.append({
                'name': meta.get('name') or md.stem,
                'type': meta.get('type', ''),
                'color': meta.get('color', ''),
                'description': meta.get('description', '')[:200],
            })
        if agents:
            categories.append({
                'category': cat_dir.name,
                'count': len(agents),
                'agents': agents,
            })
            total += len(agents)
    return {'available': True, 'categories': categories, 'total': total}


@claude_bp.route('/api/claude/agents', methods=['GET'])
def list_claude_agents():
    """列出本机 ~/.claude/agents 下的 agent 定义（缓存 30s）。"""
    now = time.time()
    if _agents_cache['data'] is None or now - _agents_cache['ts'] > _AGENTS_TTL:
        _agents_cache['data'] = _scan_agents()
        _agents_cache['ts'] = now
    return jsonify(_agents_cache['data'])


# === claude-flow 后台 worker ===

@claude_bp.route('/api/claude/workers', methods=['GET'])
def claude_workers():
    """读取 claude-flow 守护进程的 worker 实时状态。"""
    state_file = CLAUDE_FLOW_HOME / 'daemon-state.json'
    if not state_file.is_file():
        return jsonify({'available': False, 'workers': []})
    try:
        data = json.loads(state_file.read_text(encoding='utf-8'))
    except Exception as e:
        return jsonify({'available': False, 'workers': [], 'error': str(e)})

    workers = []
    for name, w in (data.get('workers') or {}).items():
        workers.append({
            'name': name,
            'isRunning': bool(w.get('isRunning')),
            'runCount': w.get('runCount', 0),
            'successCount': w.get('successCount', 0),
            'failureCount': w.get('failureCount', 0),
            'averageDurationMs': round(w.get('averageDurationMs', 0), 1),
            'lastRun': w.get('lastRun'),
            'nextRun': w.get('nextRun'),
        })
    workers.sort(key=lambda x: x['name'])
    return jsonify({
        'available': True,
        'running': bool(data.get('running')),
        'startedAt': data.get('startedAt'),
        'workers': workers,
    })


# === Claude 会话 ===

_STATUS_RANK = {
    'busy':   0,   # 正在产 token
    'active': 1,   # 8–60s 内有活动
    'recent': 2,   # 60s–5min
    'shell':  3,
    'idle':   4,
}


def _transcript_mtime(session_id, cwd):
    """找 ~/.claude/projects/<encoded-cwd>/<sessionId>.jsonl 的 mtime（秒）。

    transcript 文件每收一条用户消息或写一段 Claude 输出就会 append，比
    sessions/<pid>.json 里的 status/updatedAt 更实时反映"在干活"。
    """
    if not session_id:
        return None
    projects = CLAUDE_HOME / 'projects'
    if not projects.is_dir():
        return None
    # 快路径：cwd 已知就直接拼路径（cwd 里的 / 替换成 -）
    if cwd:
        encoded = cwd.replace('/', '-')
        f = projects / encoded / f'{session_id}.jsonl'
        if f.is_file():
            try:
                return f.stat().st_mtime
            except OSError:
                pass
    # 慢路径：glob 所有 project 目录
    try:
        for f in projects.glob(f'*/{session_id}.jsonl'):
            return f.stat().st_mtime
    except OSError:
        pass
    return None


def _pid_alive(pid):
    """Linux 用 /proc 判活，其他平台 fallback 到 os.kill(pid, 0)。"""
    if os.name != 'nt':
        return Path(f'/proc/{pid}').is_dir()
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _derive_status(raw_status, idle_sec):
    """合并 status 字段和 transcript mtime 算出最终活跃度。"""
    if raw_status == 'shell':
        return 'shell'
    if raw_status == 'busy' or idle_sec < 8:
        return 'busy'
    if idle_sec < 60:
        return 'active'
    if idle_sec < 300:
        return 'recent'
    return 'idle'


@claude_bp.route('/api/claude/sessions', methods=['GET'])
def claude_sessions():
    """列出活跃的 Claude 会话（交互 + 后台），按活跃度排序。

    数据源：~/.claude/sessions/<pid>.json，这是 Claude CLI 自己维护的注册表。
    比解析 ps cmdline 可靠得多——交互式 CLI 不会把 --session-id 暴露在命令行上。
    """
    sessions_dir = CLAUDE_HOME / 'sessions'
    if not sessions_dir.is_dir():
        return jsonify({
            'available': False, 'count': 0, 'sessions': [],
            'reason': f'{sessions_dir} 不存在',
        })

    now_ms = int(time.time() * 1000)
    out = []
    for f in sorted(sessions_dir.glob('*.json')):
        try:
            pid = int(f.stem)
        except ValueError:
            continue
        if not _pid_alive(pid):
            continue
        try:
            meta = json.loads(f.read_text(encoding='utf-8'))
        except Exception:
            continue
        # 用户产生的 session：interactive（直接对话）+ bg（后台任务）
        if meta.get('kind') not in ('interactive', 'bg'):
            continue
        if meta.get('entrypoint') != 'cli':
            continue

        started = meta.get('startedAt', 0)
        updated = meta.get('updatedAt', 0) or started
        sid = meta.get('sessionId') or ''
        cwd = meta.get('cwd') or ''
        raw_status = meta.get('status') or 'unknown'

        # transcript mtime — 真实反映 token 写入活跃度
        tm = _transcript_mtime(sid, cwd)
        last_activity_ms = max(updated, int(tm * 1000)) if tm else updated

        etime_sec = max(0, (now_ms - started) // 1000) if started else 0
        idle_sec = max(0, (now_ms - last_activity_ms) // 1000) if last_activity_ms else 0
        derived = _derive_status(raw_status, idle_sec)

        out.append({
            'pid': pid,
            'sessionId': sid,
            'sessionShort': sid[:8] if sid else f'pid{pid}',
            'name': meta.get('name') or '',
            'cwd': cwd,
            'status': raw_status,
            'derivedStatus': derived,
            'kind': meta.get('kind') or '',
            'version': meta.get('version') or '',
            'etimeSeconds': etime_sec,
            'etimeDisplay': fmt_duration(etime_sec),
            'idleSeconds': idle_sec,
            'idleDisplay': fmt_duration(idle_sec) if idle_sec >= 1 else '刚刚',
            'hasTranscript': tm is not None,
        })

    out.sort(key=lambda s: (
        _STATUS_RANK.get(s['derivedStatus'], 99),
        s['idleSeconds'],
    ))
    return jsonify({'available': True, 'count': len(out), 'sessions': out})


# === 进程总数 ===

@claude_bp.route('/api/claude/processes', methods=['GET'])
def claude_processes():
    """统计当前机器上 claude 相关进程数量（粗略）。"""
    try:
        if os.name == 'nt':
            out = subprocess.check_output(
                ['tasklist', '/FO', 'CSV', '/NH'],
                stderr=subprocess.DEVNULL, timeout=3,
            ).decode('utf-8', errors='replace')
            lines = [l for l in out.splitlines() if 'claude' in l.lower()]
        else:
            out = subprocess.check_output(
                ['ps', '-eo', 'pid,comm,args'],
                stderr=subprocess.DEVNULL, timeout=3,
            ).decode('utf-8', errors='replace')
            lines = [
                l for l in out.splitlines()
                if 'claude' in l.lower() and 'grep' not in l
            ]
        return jsonify({'available': True, 'count': len(lines)})
    except Exception as e:
        return jsonify({'available': False, 'count': 0, 'error': str(e)})
