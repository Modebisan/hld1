"""Flask 入口：组装 app、注册 blueprint、挂静态路由和健康检查。"""
from datetime import datetime

from flask import Flask, jsonify, send_from_directory
from flask_cors import CORS

from config import FRONTEND_DIR
from utils import no_cache
from workflow import workflow_bp
from claude_info import claude_bp


def create_app():
    app = Flask(__name__)
    CORS(app)
    app.register_blueprint(workflow_bp)
    app.register_blueprint(claude_bp)

    @app.route('/', methods=['GET'])
    def serve_index():
        return no_cache(send_from_directory(FRONTEND_DIR, 'index.html'))

    @app.route('/<path:filename>', methods=['GET'])
    def serve_static(filename):
        """提供前端静态文件（styles.css、app.js 等），禁用浏览器缓存。"""
        target = (FRONTEND_DIR / filename).resolve()
        try:
            target.relative_to(FRONTEND_DIR)
        except ValueError:
            return jsonify({'error': 'Forbidden'}), 403
        if not target.is_file():
            return jsonify({'error': 'Not Found'}), 404
        return no_cache(send_from_directory(FRONTEND_DIR, filename))

    @app.route('/api/health', methods=['GET'])
    def health_check():
        return jsonify({
            'status': 'healthy',
            'service': 'AI Workflow Visualizer Backend',
            'timestamp': datetime.now().isoformat(),
        })

    @app.errorhandler(404)
    def not_found(_):
        return jsonify({'error': 'Not Found', 'message': '请求的资源不存在'}), 404

    @app.errorhandler(500)
    def server_error(_):
        return jsonify({'error': 'Internal Server Error', 'message': '服务器内部错误'}), 500

    return app


if __name__ == '__main__':
    app = create_app()
    print(">>> 启动本地 AI 工作流可视化后端服务...")
    print("API 地址: http://localhost:5000")
    print("SSE 状态流: http://localhost:5000/api/workflow/status")
    print("\n按 Ctrl+C 停止服务器")
    app.run(host='0.0.0.0', port=5000, debug=True, threaded=True)
