# 本地 AI 工作流可视化 —— 红绿灯状态

一个 **DeepSeek TUI 驱动的本地红绿灯状态显示系统**，用四种颜色实时反映 AI 推理过程。后端 Flask + SSE 实时推送，前端纯 HTML/CSS/JS，零依赖即可运行。

## 状态含义

| 颜色 | 状态 | 含义 |
|------|------|------|
| 🔵 蓝 | idle | 等待用户输入 |
| 🟢 绿 | running | AI 正在处理（思考/调用工具/生成） |
| 🟡 黄 | buffering | 等待工具返回结果 |
| 🔴 红 | completed | 本轮处理完成 |

触发源为 **DeepSeek TUI 自身** —— 每次处理请求时，TUI 自动向本后端推送状态更新，前端通过 SSE 实时展示。

## 项目结构

```
ai-workflow-visualizer/
├── backend/
│   ├── app.py              # Flask 后端（SSE + REST API）
│   └── requirements.txt    # Python 依赖
├── vanilla-js/
│   ├── index.html           # 前端页面
│   ├── styles.css           # 样式（深色主题 + 响应式）
│   └── app.js               # JS 逻辑（SSE 监听 + DOM 更新）
├── start.bat                # Windows 一键启动脚本
└── README.md
```

## 安装与启动

### 环境要求

- Python 3.8+
- 浏览器（Chrome / Edge / Firefox）

### 方式一：一键启动（Windows）

双击 `start.bat`，自动安装依赖、启动后端、打开前端页面。

### 方式二：手动启动

```bash
# 1. 进入项目目录
cd ai-workflow-visualizer

# 2. 安装依赖
pip install -r backend/requirements.txt

# 3. 启动后端（端口 5000）
python backend/app.py

# 4. 打开前端（另开一个终端或在浏览器中直接打开）
start vanilla-js/index.html
```

后端启动后，控制台会显示：

```
>>> 启动本地 AI 工作流可视化后端服务...
API 地址: http://localhost:5000
SSE 状态流: http://localhost:5000/api/workflow/status
触发工作流: POST http://localhost:5000/api/workflow/trigger
```

## API 文档

| 端点 | 方法 | 说明 |
|------|------|------|
| `/api/health` | GET | 健康检查 |
| `/api/workflow/status` | GET | SSE 实时状态流 |
| `/api/workflow/status-once` | GET | 获取一次状态（轮询用） |
| `/api/workflow/trigger` | POST | 触发模拟工作流（演示用） |
| `/api/workflow/status-update` | POST | 手动更新状态（对接真实 AI） |

### 手动更新状态

```bash
curl -X POST http://localhost:5000/api/workflow/status-update \
  -H "Content-Type: application/json" \
  -d '{"status": "running", "progress": 50, "message": "推理进行中..."}'
```

Python 示例：

```python
import urllib.request, json

def push_status(status, progress, message):
    data = json.dumps({"status": status, "progress": progress, "message": message}).encode()
    req = urllib.request.Request(
        "http://localhost:5000/api/workflow/status-update",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    urllib.request.urlopen(req)
```

## 对接自己的 AI 推理

在 `backend/app.py` 中找到 `simulate_workflow()` 方法，替换为你的 AI 推理代码，通过 `self.set_status()` 推送状态即可。

或者通过 `/api/workflow/status-update` 端点，从外部脚本主动推送状态。

## 技术栈

- **后端**: Flask + Flask-CORS + Server-Sent Events (SSE)
- **前端**: 原生 HTML/CSS/JavaScript（无框架依赖）
- **通信**: SSE 长连接 + REST API
- **状态管理**: 线程安全锁 (threading.Lock)
