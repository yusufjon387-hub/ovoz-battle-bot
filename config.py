import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.strip().isdigit()]
DB_PATH = os.getenv("DB_PATH", "bot.db").strip() or "bot.db"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

_port_raw = os.getenv("PORT", "").strip()
if _port_raw.isdigit():
    PORT = int(_port_raw)
elif os.getenv("RENDER"):
    PORT = 10000
else:
    PORT = 0

RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip().rstrip("/")
_BASE_URL = WEBHOOK_URL or RENDER_EXTERNAL_URL
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/") or (f"{_BASE_URL}/webapp" if _BASE_URL else "")
KEEP_ALIVE_URL = (os.getenv("KEEP_ALIVE_URL", "").strip().rstrip("/") or RENDER_EXTERNAL_URL)
KEEP_ALIVE_INTERVAL = max(60, int(os.getenv("KEEP_ALIVE_INTERVAL", "300") or 300))
USE_WEBHOOK = os.getenv("USE_WEBHOOK", "auto").strip().lower()
