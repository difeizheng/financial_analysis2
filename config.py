"""
全局配置文件
在项目根目录创建 .env 文件，配置 LLM 连接信息：

  # 方式一：Anthropic Claude（原生 SDK）
  LLM_PROVIDER=anthropic
  LLM_API_KEY=sk-ant-xxxx
  LLM_MODEL=claude-sonnet-4-6

  # 方式二：OpenAI 或任意兼容 OpenAI 协议的平台
  LLM_PROVIDER=openai
  LLM_BASE_URL=https://api.openai.com/v1
  LLM_API_KEY=sk-xxxx
  LLM_MODEL=gpt-4o

  # 方式三：DeepSeek
  LLM_PROVIDER=openai
  LLM_BASE_URL=https://api.deepseek.com/v1
  LLM_API_KEY=sk-xxxx
  LLM_MODEL=deepseek-chat

  # 方式四：本地 Ollama
  LLM_PROVIDER=openai
  LLM_BASE_URL=http://localhost:11434/v1
  LLM_API_KEY=ollama
  LLM_MODEL=qwen2.5:14b
"""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# 项目根目录
BASE_DIR = Path(__file__).parent

# 数据库
DB_PATH = BASE_DIR / "db" / "financial.db"

# 上传文件存储目录
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

# ─── LLM 通用配置 ─────────────────────────────────────────────────────────────
# LLM_PROVIDER: "anthropic" 使用原生 Anthropic SDK；"openai" 使用 OpenAI 兼容协议
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")
LLM_API_KEY   = os.getenv("LLM_API_KEY", "")
LLM_MODEL     = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
# LLM_BASE_URL 仅在 openai 模式下生效；留空则使用官方 OpenAI 地址
LLM_BASE_URL  = os.getenv("LLM_BASE_URL", "")

# LLM识别时发送的最大行数（防止token超限）
LLM_PREVIEW_ROWS = 20

# 应用信息
APP_TITLE = "财务报表分析系统"
APP_ICON = "📊"
