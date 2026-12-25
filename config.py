import base64, hashlib, os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
OWNER_ID = int(os.getenv("OWNER_ID") or 0)
# MASTER_KEY is optional: without it the key is derived from the bot token
MASTER_KEY = (base64.b64decode(os.getenv("MASTER_KEY")) if os.getenv("MASTER_KEY")
              else hashlib.sha256(b"appbuilder-master:" + BOT_TOKEN.encode()).digest())
def _env(name, default=""):
    return (os.getenv(name) or default).strip()

PROVIDERS = [
    ("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     _env("GEMINI_API_KEY"), _env("GEMINI_MODEL", "gemini-3.8-flash"), "max_tokens"),
    ("Groq", "https://api.groq.com/openai/v1/chat/completions",
     _env("GROQ_API_KEY"), _env("GROQ_MODEL", "openai/gpt-oss-120b"), "max_completion_tokens"),
    ("OpenAI", "https://api.openai.com/v1/chat/completions",
     _env("OPENAI_API_KEY"), _env("OPENAI_MODEL", "gpt-6-luna"), "max_completion_tokens"),
]
DATA_DIR = Path(os.getenv("DATA_DIR") or "data")
BACKUP_DIR = Path(os.getenv("BACKUP_DIR") or "backups")
