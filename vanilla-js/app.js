class TrafficLightWorkflow {
  constructor() {
    this.workflowStatus = {
      status: 'idle',
      progress: 0,
      message: '正在连接...',
      timestamp: new Date().toLocaleTimeString('zh-CN')
    };
    this.initElements();
    this.startMonitoring();
  }

  initElements() {
    this.elements = {
      statusBulb:   document.getElementById('statusBulb'),
      statusTitle:  document.getElementById('statusTitle'),
      statusMessage: document.getElementById('statusMessage'),
      progressValue: document.getElementById('progressValue'),
      progressFill:  document.getElementById('progressFill'),
      infoStatus:   document.getElementById('infoStatus'),
      infoTime:     document.getElementById('infoTime'),
      infoProgress: document.getElementById('infoProgress')
    };
  }

  getStatusColor() {
    switch (this.workflowStatus.status) {
      case 'idle':      return '#3b82f6';
      case 'running':   return '#10b981';
      case 'buffering': return '#f59e0b';
      case 'completed': return '#ef4444';
      default:          return '#71717a';
    }
  }

  getStatusText() {
    switch (this.workflowStatus.status) {
      case 'idle':      return '空闲';
      case 'running':   return '运行中';
      case 'buffering': return '系统繁忙';
      case 'completed': return '刚完成';
      default:          return '未知';
    }
  }

  updateUI() {
    const color      = this.getStatusColor();
    const statusText = this.getStatusText();
    const { progress, message, timestamp, status } = this.workflowStatus;

    this.elements.statusBulb.style.backgroundColor = color;
    this.elements.statusBulb.style.boxShadow = `0 0 24px ${color}66`;
    this.elements.statusBulb.dataset.status = status;
    this.elements.statusTitle.textContent = statusText;
    this.elements.statusMessage.textContent = message;
    this.elements.progressValue.textContent = `${progress}%`;
    this.elements.progressFill.style.width = `${progress}%`;
    this.elements.progressFill.style.backgroundColor = color;
    this.elements.infoStatus.textContent = statusText;
    this.elements.infoTime.textContent = timestamp;
    this.elements.infoProgress.textContent = `${progress}%`;
  }

  async poll() {
    try {
      const r = await fetch('/api/workflow/status-once', { cache: 'no-store' });
      if (!r.ok) return;
      const data = await r.json();
      this.workflowStatus = {
        ...data,
        timestamp: new Date().toLocaleTimeString('zh-CN')
      };
      this.updateUI();
      this._flashLive();
    } catch (_) {
      // 静默重试 — 不闪烁错误文字，下个 tick 再试
    }
  }

  _flashLive() {
    const dot = document.getElementById('liveDot');
    const time = document.getElementById('liveTime');
    if (dot) {
      dot.classList.remove('flash');
      // 强制 reflow 让动画可以重启
      void dot.offsetWidth;
      dot.classList.add('flash');
    }
    if (time) time.textContent = new Date().toLocaleTimeString('zh-CN');
  }

  startMonitoring() {
    this.updateUI();
    this.poll();
    setInterval(() => this.poll(), 2000);
  }
}

class ClaudeDashboard {
  constructor(base = '') {
    this.base = base;
    this.el = {
      agentTotal:    document.getElementById('dashAgentTotal'),
      procCount:     document.getElementById('dashProcCount'),
      sessionCount:  document.getElementById('dashSessionCount'),
      daemonStatus:  document.getElementById('dashDaemonStatus'),
      daemonChip:    document.getElementById('dashDaemonChip'),
      sessionGrid:   document.getElementById('sessionGrid'),
      workerGrid:    document.getElementById('workerGrid'),
      agentCategories: document.getElementById('agentCategories')
    };
    // 事件委托：sessionGrid 上的复制按钮
    if (this.el.sessionGrid) {
      this.el.sessionGrid.addEventListener('click', (e) => {
        const btn = e.target.closest('.copy-btn');
        if (!btn) return;
        e.preventDefault();
        this._copyToClipboard(btn.dataset.cmd || '', btn);
      });
    }
    this.refresh();
    setInterval(() => this.refresh(), 3000);
  }

  async fetchJson(path) {
    try {
      const r = await fetch(this.base + path, { cache: 'no-store' });
      if (!r.ok) return null;
      return await r.json();
    } catch (_) { return null; }
  }

  async refresh() {
    const [agents, workers, procs, sessions] = await Promise.all([
      this.fetchJson('/api/claude/agents'),
      this.fetchJson('/api/claude/workers'),
      this.fetchJson('/api/claude/processes'),
      this.fetchJson('/api/claude/sessions')
    ]);
    this.renderAgents(agents);
    this.renderWorkers(workers);
    this.renderProcs(procs);
    this.renderSessions(sessions);
  }

  renderSessions(data) {
    if (!data || !data.available) {
      this.el.sessionCount.textContent = '0';
      this.el.sessionGrid.innerHTML =
        '<div class="placeholder">无法读取 Claude 会话信息</div>';
      return;
    }
    this.el.sessionCount.textContent = data.count;
    if (data.count === 0) {
      this.el.sessionGrid.innerHTML =
        '<div class="placeholder">当前没有活跃的 Claude 会话</div>';
      return;
    }
    const labelMap = {
      busy:   '正在工作',
      active: '刚刚活动',
      recent: '近期使用',
      shell:  'shell',
      idle:   '空闲',
    };
    const kindLabel = { interactive: '交互', bg: '后台' };
    this.el.sessionGrid.innerHTML = data.sessions.map(s => {
      const ds = s.derivedStatus || s.status || 'idle';
      const title = s.name ? s.name : `session-${s.sessionShort}`;
      const cwdShort = (s.cwd || '').split('/').filter(Boolean).slice(-2).join('/') || '/';
      const label = labelMap[ds] || ds;
      const cmd = this._buildResumeCmd(s.cwd, s.sessionId);
      const kTag = kindLabel[s.kind] || s.kind || '';
      return `
        <div class="session-card status-${this.escape(ds)} kind-${this.escape(s.kind || '')}">
          <button class="copy-btn" data-cmd="${this.escape(cmd)}"
                  title="复制：${this.escape(cmd)}">
            <span class="copy-icon">⧉</span>
          </button>
          <div class="session-card-top">
            <div class="session-status-row">
              <span class="status-pill pill-${this.escape(ds)}">
                <span class="status-pill-dot"></span>${this.escape(label)}
              </span>
              ${kTag ? `<span class="kind-tag kind-tag-${this.escape(s.kind)}">${this.escape(kTag)}</span>` : ''}
              <span class="session-etime">运行 ${this.escape(s.etimeDisplay)}</span>
            </div>
            <div class="session-title" title="${this.escape(s.sessionId)}">
              ${this.escape(title)}
            </div>
            <div class="session-cwd" title="${this.escape(s.cwd)}">
              <span class="cwd-icon">📁</span>
              <span class="cwd-text">${this.escape(cwdShort)}</span>
            </div>
          </div>
          <div class="session-card-foot">
            <span>最近活跃 ${this.escape(s.idleDisplay)}前</span>
            <span class="session-pid">PID ${s.pid}</span>
          </div>
        </div>
      `;
    }).join('');
  }

  _buildResumeCmd(cwd, sessionId) {
    // POSIX 安全单引号：把内部单引号替换成 '\''
    const q = (cwd || '').replace(/'/g, "'\\''");
    return `cd '${q}' && claude --resume ${sessionId || ''}`;
  }

  async _copyToClipboard(text, btn) {
    const icon = btn.querySelector('.copy-icon');
    const setOk = () => {
      btn.classList.add('copied');
      if (icon) icon.textContent = '✓';
      setTimeout(() => {
        btn.classList.remove('copied');
        if (icon) icon.textContent = '⧉';
      }, 1500);
    };
    try {
      await navigator.clipboard.writeText(text);
      setOk();
    } catch (_) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch (_) {}
      ta.remove();
      setOk();
    }
  }

  renderAgents(data) {
    if (!data || !data.available) {
      this.el.agentTotal.textContent = 'N/A';
      this.el.agentCategories.innerHTML =
        '<div class="placeholder">未在本机找到 ~/.claude/agents 目录</div>';
      return;
    }
    this.el.agentTotal.textContent = data.total;
    this.el.agentCategories.innerHTML = data.categories.map(c => `
      <div class="cat-card" title="${this.escape(c.agents.slice(0,5).map(a => a.name).join('\\n'))}">
        <span class="cat-name">${this.escape(c.category)}</span>
        <span class="cat-count">${c.count}</span>
      </div>
    `).join('');
  }

  renderWorkers(data) {
    if (!data || !data.available) {
      this.el.daemonStatus.textContent = '未运行';
      this.el.daemonChip.classList.remove('daemon-up');
      this.el.daemonChip.classList.add('daemon-down');
      this.el.workerGrid.innerHTML =
        '<div class="placeholder">未找到 ~/.claude-flow/daemon-state.json</div>';
      return;
    }
    this.el.daemonStatus.textContent = data.running ? '运行中' : '已停止';
    this.el.daemonChip.classList.toggle('daemon-up', data.running);
    this.el.daemonChip.classList.toggle('daemon-down', !data.running);

    if (!data.workers.length) {
      this.el.workerGrid.innerHTML =
        '<div class="placeholder">没有注册的 worker</div>';
      return;
    }
    this.el.workerGrid.innerHTML = data.workers.map(w => `
      <div class="worker-card ${w.isRunning ? 'running' : ''}">
        <div class="worker-name">
          <span class="worker-dot"></span>${this.escape(w.name)}
        </div>
        <div class="worker-meta">
          ${w.isRunning ? '运行中' : '空闲'} · 已跑 ${w.runCount} 次
          ${w.failureCount > 0 ? `· <span style="color:#dc2626">失败 ${w.failureCount}</span>` : ''}
        </div>
        <div class="worker-meta">
          均耗 ${this.fmtMs(w.averageDurationMs)} · 上次 ${this.fmtTime(w.lastRun)}
        </div>
        <div class="worker-meta">下次 ${this.fmtTime(w.nextRun)}</div>
      </div>
    `).join('');
  }

  renderProcs(data) {
    this.el.procCount.textContent = (data && data.available) ? data.count : 'N/A';
  }

  fmtMs(ms) {
    if (!ms) return '0ms';
    if (ms < 1000) return `${ms.toFixed(1)}ms`;
    if (ms < 60000) return `${(ms/1000).toFixed(1)}s`;
    return `${(ms/60000).toFixed(1)}min`;
  }

  fmtTime(iso) {
    if (!iso) return '--';
    const d = new Date(iso);
    if (isNaN(d)) return '--';
    return d.toLocaleTimeString('zh-CN', { hour12: false });
  }

  escape(s) {
    return String(s).replace(/[&<>"']/g,
      c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  }
}

document.addEventListener('DOMContentLoaded', () => {
  new TrafficLightWorkflow();
  new ClaudeDashboard();
});
