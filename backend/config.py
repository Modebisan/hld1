"""路径常量。"""
import os
from pathlib import Path

CLAUDE_HOME = Path(os.environ.get('CLAUDE_HOME', Path.home() / '.claude'))
CLAUDE_FLOW_HOME = Path(os.environ.get('CLAUDE_FLOW_HOME', Path.home() / '.claude-flow'))
FRONTEND_DIR = (Path(__file__).resolve().parent.parent / 'vanilla-js')
