"""
TorunNet SOC — Enterprise Merkezi Yapılandırma
v4.1 — SECRET_KEY zorunlu, RATELIMIT aktif, DB_PATH tekrar kullanımı düzeltildi
"""
import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _zorunlu_env(key: str) -> str:
    """Ortam değişkeni yoksa uygulamayı başlatmayı engeller."""
    val = os.getenv(key, "")
    if not val:
        raise ValueError(
            f"[KRITIK] '{key}' ortam değişkeni tanımlanmamış! "
            f"Lütfen .env dosyasını kontrol edin."
        )
    return val


LOG_DIR = os.path.join(BASE_DIR, "logs")
os.makedirs(LOG_DIR, exist_ok=True)


class Config:
    # ── Güvenlik ve AI API Keyleri ───────────────────────────────────────────
    SECRET_KEY         = _zorunlu_env("SECRET_KEY")
    
    # EKSİK OLAN KISIM BURASIYDI: OPENROUTER AYARLARI EKLENDİ
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
    OPENROUTER_MODEL   = os.getenv("OPENROUTER_MODEL", "mistralai/mistral-7b-instruct:free")
    
    # Gemini (Kullanılmıyor, fallback için boş kalabilir)
    GEMINI_API_KEY     = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL       = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    # ── Flask ─────────────────────────────────────────────────────────────────
    FLASK_ENV   = os.getenv("FLASK_ENV", "production")
    FLASK_DEBUG = os.getenv("FLASK_DEBUG", "0") == "1"
    TESTING     = False

    # ── Veritabanı ────────────────────────────────────────────────────────────
    DB_NAME = os.getenv("DB_NAME", "AgAnaliz_Pro.db")
    DB_PATH = os.path.join(BASE_DIR, DB_NAME)
    SQLALCHEMY_DATABASE_URI        = f"sqlite:///{DB_PATH}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS      = {
        "connect_args": {"check_same_thread": False, "timeout": 20},
    }

    # ── Oturum ────────────────────────────────────────────────────────────────
    SESSION_LIFETIME_HOURS      = int(os.getenv("SESSION_LIFETIME_HOURS", "8"))
    PERMANENT_SESSION_LIFETIME  = timedelta(hours=SESSION_LIFETIME_HOURS)
    SESSION_COOKIE_HTTPONLY     = True
    SESSION_COOKIE_SAMESITE     = "Lax"
    SESSION_COOKIE_SECURE       = os.getenv("SESSION_COOKIE_SECURE", "0") == "1"

    # ── CSRF ──────────────────────────────────────────────────────────────────
    WTF_CSRF_ENABLED    = True
    WTF_CSRF_TIME_LIMIT = 3600

    # ── Rate Limiting ─────────────────────────────────────────────────────────
    RATELIMIT_ENABLED         = True
    RATELIMIT_DEFAULT         = "200 per hour"
    RATELIMIT_STORAGE_URL     = "memory://"
    RATELIMIT_HEADERS_ENABLED = True

    # ── Loglama ───────────────────────────────────────────────────────────────
    LOG_DIR          = LOG_DIR
    LOG_FILE         = os.path.join(LOG_DIR, "torunnet.log")
    LOG_MAX_BYTES    = 10 * 1024 * 1024   # 10 MB
    LOG_BACKUP_COUNT = 5
    LOG_LEVEL        = os.getenv("LOG_LEVEL", "INFO")

    # ── Brute-Force ───────────────────────────────────────────────────────────
    MAX_LOGIN_ATTEMPTS = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
    LOCKOUT_MINUTES    = int(os.getenv("LOCKOUT_MINUTES", "10"))

    # ── SLA ───────────────────────────────────────────────────────────────────
    SLA_TEHLIKE_GUN = int(os.getenv("SLA_TEHLIKE_GUN", "7"))
    SLA_KRITIK_GUN  = int(os.getenv("SLA_KRITIK_GUN",  "14"))

    # ── SSE ───────────────────────────────────────────────────────────────────
    SSE_RETRY_MS  = 1500
    MAX_LOG_CHARS = 15_000

    # ── CSP ───────────────────────────────────────────────────────────────────
    CSP_POLICY = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' "
        "https://cdn.jsdelivr.net https://unpkg.com https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' data: https://quickchart.io; "
        "connect-src 'self'; "
        "frame-ancestors 'none';"
    )

    # ── Waitress ──────────────────────────────────────────────────────────────
    WAITRESS_HOST    = os.getenv("HOST", "0.0.0.0")
    WAITRESS_PORT    = int(os.getenv("PORT", "8081"))
    WAITRESS_THREADS = int(os.getenv("THREADS", "8"))

    # ── Tarama Güvenliği ──────────────────────────────────────────────────────
    MAX_IP_BLOK_BOYUTU = 2048

    # ── Build Versiyonu (önbellek kırma) ──────────────────────────────────────
    BUILD_VERSION = os.getenv("BUILD_VERSION", "1")