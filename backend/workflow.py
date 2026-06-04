"""工作流相关：红绿灯状态推导、SSE 流、模拟工作流。

主要职责：
- `compute_real_workflow_state()`：从 ~/.claude-flow/daemon-state.json 推算
  红绿灯状态（idle/running/buffering/completed）
- `WorkflowManager`：保留的演示用模拟工作流（外部脚本可通过
  /api/workflow/status-update 推真实状态进来）
- `workflow_bp`：四个 /api/workflow/* 端点的 Blueprint
"""
import json
import threading
import time
from datetime import datetime, timezone
from enum import Enum

from flask import Blueprint, Response, jsonify, request

from config import CLAUDE_FLOW_HOME
from utils import fmt_duration, fmt_ms, parse_iso


workflow_bp = Blueprint('workflow', __name__)


# === 演示模式：内存里的工作流状态（外部脚本可通过 status-update 端点推送）===

class WorkflowStatus(Enum):
    IDLE = 'idle'
    RUNNING = 'running'
    BUFFERING = 'buffering'
    COMPLETED = 'completed'


class WorkflowManager:
    """线程安全的内存状态管理器；演示动画 + 外部接入入口。"""

    def __init__(self):
        self._lock = threading.Lock()
        self._status = {
            'status': WorkflowStatus.IDLE.value,
            'progress': 0,
            'message': '等待输入...',
            'timestamp': datetime.now().isoformat(),
        }

    def set_status(self, status, progress, message):
        with self._lock:
            self._status = {
                'status': status,
                'progress': progress,
                'message': message,
                'timestamp': datetime.now().isoformat(),
            }

    def get_status(self):
        with self._lock:
            return self._status.copy()

    def simulate_workflow(self):
        """6 秒演示动画：running → buffering → completed。"""
        try:
            self.set_status(WorkflowStatus.RUNNING.value, 10, '初始化中...')
            time.sleep(1)
            self.set_status(WorkflowStatus.RUNNING.value, 30, '推理进行中...')
            time.sleep(1)
            self.set_status(WorkflowStatus.RUNNING.value, 50, '推理进行中...')
            time.sleep(1)
            self.set_status(WorkflowStatus.BUFFERING.value, 70, '数据传输缓冲中...')
            time.sleep(2)
            self.set_status(WorkflowStatus.RUNNING.value, 90, '推理完成，后处理中...')
            time.sleep(1)
            self.set_status(WorkflowStatus.COMPLETED.value, 100, '推理完成！')
        except Exception as e:
            print(f"工作流执行错误: {e}")
            self.set_status(WorkflowStatus.COMPLETED.value, 0, f'错误: {str(e)}')


workflow_manager = WorkflowManager()


# === 真实状态：从 claude-flow daemon-state.json 推导 ===

def compute_real_workflow_state():
    """根据当前活跃 worker 数推导红绿灯状态。

    映射规则：
      - 2+ worker 在跑   → buffering (黄, 系统繁忙)
      - 1 worker  在跑   → running   (绿)
      - 0 worker 在跑，且 8 秒内有完成 → completed (红, 短暂)
      - 其余                          → idle      (蓝)
    """
    state_file = CLAUDE_FLOW_HOME / 'daemon-state.json'
    now = datetime.now(timezone.utc)
    base_ts = datetime.now().isoformat()

    if not state_file.is_file():
        return {
            'status': 'idle', 'progress': 0,
            'message': '未检测到 claude-flow daemon（仪表盘下方仍可显示 agent 目录）',
            'timestamp': base_ts,
        }

    try:
        data = json.loads(state_file.read_text(encoding='utf-8'))
    except Exception as e:
        return {
            'status': 'idle', 'progress': 0,
            'message': f'读取 daemon-state 失败: {e}',
            'timestamp': base_ts,
        }

    workers = data.get('workers') or {}
    if not workers:
        return {
            'status': 'idle', 'progress': 0,
            'message': 'daemon 已启动，但没有注册的 worker',
            'timestamp': base_ts,
        }

    running = [n for n, w in workers.items() if w.get('isRunning')]
    total = len(workers)

    if len(running) >= 2:
        return {
            'status': 'buffering',
            'progress': int(len(running) / total * 100),
            'message': f'系统繁忙：{len(running)} 个 worker 同时运行（{", ".join(sorted(running))}）',
            'timestamp': base_ts,
        }
    if len(running) == 1:
        return {
            'status': 'running',
            'progress': int(1 / total * 100),
            'message': f'{running[0]} 正在运行',
            'timestamp': base_ts,
        }

    # 全部空闲：看是不是刚有完成
    recent = None
    for name, w in workers.items():
        t = parse_iso(w.get('lastRun'))
        if not t:
            continue
        delta = (now - t).total_seconds()
        if 0 <= delta < 8 and (recent is None or delta < recent[1]):
            recent = (name, delta, w.get('averageDurationMs', 0))

    if recent:
        name, delta, avg = recent
        return {
            'status': 'completed',
            'progress': 100,
            'message': f'{name} 刚完成（{int(delta)}秒前 · 均耗 {fmt_ms(avg)}）',
            'timestamp': base_ts,
        }

    # 找下一次最快启动的
    next_w = None
    for name, w in workers.items():
        t = parse_iso(w.get('nextRun'))
        if not t:
            continue
        delta = (t - now).total_seconds()
        if delta > 0 and (next_w is None or delta < next_w[1]):
            next_w = (name, delta)

    msg = '所有 worker 空闲'
    if next_w:
        name, delta = next_w
        msg = f'空闲；下次 {name} 在 {fmt_duration(delta)}后启动'

    return {
        'status': 'idle', 'progress': 0,
        'message': msg, 'timestamp': base_ts,
    }


# === 路由 ===

@workflow_bp.route('/api/workflow/status', methods=['GET'])
def workflow_status_stream():
    """SSE — 实时推送 claude-flow worker 的红绿灯状态。

    在 VSCode 端口转发等会缓冲长连接的代理下不稳；前端默认走
    /api/workflow/status-once 短轮询。此端点保留向后兼容。
    """
    def generate():
        first = compute_real_workflow_state()
        yield f"data: {json.dumps(first, ensure_ascii=False)}\n\n"
        last = first
        while True:
            cur = compute_real_workflow_state()
            if (cur['status'], cur['progress'], cur['message']) != \
               (last['status'], last['progress'], last['message']):
                yield f"data: {json.dumps(cur, ensure_ascii=False)}\n\n"
                last = cur
            time.sleep(1)

    return Response(generate(), mimetype='text/event-stream', headers={
        'Cache-Control': 'no-cache',
        'X-Accel-Buffering': 'no',
    })


@workflow_bp.route('/api/workflow/status-once', methods=['GET'])
def workflow_status_once():
    """轮询用 — 获取一次真实状态。"""
    return jsonify(compute_real_workflow_state())


@workflow_bp.route('/api/workflow/trigger', methods=['POST'])
def trigger_workflow():
    """触发演示用的模拟工作流（不影响真实状态显示）。"""
    try:
        data = request.get_json()
        timestamp = data.get('timestamp', datetime.now().isoformat())
        print(f"[{timestamp}] 收到工作流触发请求")
        t = threading.Thread(target=workflow_manager.simulate_workflow)
        t.daemon = True
        t.start()
        return jsonify({
            'success': True,
            'message': '工作流已触发',
            'timestamp': timestamp,
        })
    except Exception as e:
        print(f"触发工作流失败: {e}")
        return jsonify({'success': False, 'message': f'错误: {str(e)}'}), 500


@workflow_bp.route('/api/workflow/status-update', methods=['POST'])
def update_workflow_status():
    """外部脚本主动推送状态（对接真实 AI 推理用）。"""
    try:
        data = request.get_json()
        status = data.get('status', 'completed')
        progress = data.get('progress', 0)
        message = data.get('message', '')

        valid_statuses = [s.value for s in WorkflowStatus]
        if status not in valid_statuses:
            return jsonify({
                'success': False,
                'message': f'无效的状态值。允许: {valid_statuses}',
            }), 400

        if not 0 <= progress <= 100:
            return jsonify({
                'success': False,
                'message': '进度必须在 0-100 之间',
            }), 400

        workflow_manager.set_status(status, progress, message)
        return jsonify({
            'success': True,
            'message': '状态已更新',
            'current_status': workflow_manager.get_status(),
        })
    except Exception as e:
        print(f"更新状态失败: {e}")
        return jsonify({'success': False, 'message': f'错误: {str(e)}'}), 500
