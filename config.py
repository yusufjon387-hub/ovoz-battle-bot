import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x.strip().isdigit()]
DB_PATH = os.getenv("DB_PATH", "bot.db").strip() or "bot.db"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
NEON_BACKUP_URL = os.getenv("NEON_BACKUP_URL", "").strip()

_port_raw = os.getenv("PORT", "").strip()
if _port_raw.isdigit():
    PORT = int(_port_raw)
elif any(os.getenv(k) for k in ("RENDER", "SUGA", "SUGA_APP_ID", "SUGA_URL", "APP_URL", "PUBLIC_URL", "WEBHOOK_URL")):
    PORT = 8080 if not os.getenv("RENDER") else 10000
else:
    PORT = 0

RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
SUGA_URL = (os.getenv("SUGA_URL") or os.getenv("PUBLIC_URL") or os.getenv("APP_URL") or "").strip().rstrip("/")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "").strip().rstrip("/")
_BASE_URL = WEBHOOK_URL or SUGA_URL or RENDER_EXTERNAL_URL
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip().rstrip("/") or (f"{_BASE_URL}/webapp" if _BASE_URL else "")
KEEP_ALIVE_URL = (os.getenv("KEEP_ALIVE_URL", "").strip().rstrip("/") or _BASE_URL)
KEEP_ALIVE_INTERVAL = max(60, int(os.getenv("KEEP_ALIVE_INTERVAL", "300") or 300))
USE_WEBHOOK = os.getenv("USE_WEBHOOK", "auto").strip().lower()
BOT_OWNER = os.getenv("BOT_OWNER", "@yusufjon_uzc").strip()
OFFICIAL_CHANNEL = os.getenv("OFFICIAL_CHANNEL", "@yusufjondev").strip()
