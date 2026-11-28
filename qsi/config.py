"""Central configuration. Every value can be overridden by an environment variable
(set them in Render's dashboard, or in a .env file next to app.py when running locally)."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("QSI_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _load_dotenv():
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()

DB_PATH = DATA_DIR / "qsi_cache.sqlite3"
UNIVERSE_CSV = DATA_DIR / "universe.csv"
SCAN_JSON = DATA_DIR / "scan_results.json"

CACHE_TTL_HOURS = float(os.environ.get("QSI_CACHE_TTL_HOURS", "12"))
FILINGS_TTL_HOURS = float(os.environ.get("QSI_FILINGS_TTL_HOURS", "6"))

# Optional PIN. When set, every /api call must send header X-App-Pin with this value.
# Strongly recommended on Render so strangers cannot burn your AI quota.
APP_PIN = os.environ.get("APP_PIN", "").strip()

# AI provider: "gemini" (Google AI Studio free tier) or "openai" (any OpenAI-compatible
# endpoint, e.g. Groq's free tier). Keys can also be supplied per-device from Settings.
AI_PROVIDER = os.environ.get("AI_PROVIDER", "gemini").strip().lower()
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-latest").strip()
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "").strip()
OPENAI_BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.groq.com/openai/v1").strip()
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "llama-3.3-70b-versatile").strip()

# Where the screener reads full-universe scan results from. If set (e.g. the raw GitHub
# URL of data/scan_results.json), the app fetches the latest nightly scan from there.
SCAN_URL = os.environ.get("SCAN_URL", "").strip()

USER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
