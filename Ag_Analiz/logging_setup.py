"""
TorunNet SOC — Kurumsal Loglama Modülü
JSON RotatingFileHandler + renkli konsol. Tüm modüller bu modülden logger alır.
"""
import json
import logging
import logging.handlers
import traceback
from datetime import datetime, timezone

_configured = False


class _JsonFormatter(logging.Formatter):
    _MAP = {logging.DEBUG: "DEBUG", logging.INFO: "INFO",
            logging.WARNING: "WARNING", logging.ERROR: "ERROR",
            logging.CRITICAL: "CRITICAL"}

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts":      datetime.now(tz=timezone.utc).isoformat(),
            "level":   self._MAP.get(record.levelno, "UNKNOWN"),
            "logger":  record.name,
            "message": record.getMessage(),
            "func":    record.funcName,
            "line":    record.lineno,
        }
        if record.exc_info:
            payload["exception"] = traceback.format_exception(*record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


class _ColorFormatter(logging.Formatter):
    _COLORS = {
        logging.DEBUG:    "\033[36m",
        logging.INFO:     "\033[32m",
        logging.WARNING:  "\033[33m",
        logging.ERROR:    "\033[31m",
        logging.CRITICAL: "\033[35m",
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self._COLORS.get(record.levelno, self.RESET)
        fmt = (
            f"%(asctime)s {color}[%(levelname)-8s]{self.RESET} "
            "%(name)-22s %(message)s"
        )
        return logging.Formatter(fmt, datefmt="%Y-%m-%d %H:%M:%S").format(record)


def setup_logging(config=None) -> None:
    global _configured
    if _configured:
        return
    _configured = True

    from config import Config
    cfg = config or Config

    level = getattr(logging, cfg.LOG_LEVEL.upper(), logging.INFO)
    root  = logging.getLogger()
    root.setLevel(level)

    # ── Dosya Handler ─────────────────────────────────────────────────────────
    fh = logging.handlers.RotatingFileHandler(
        filename    = cfg.LOG_FILE,
        maxBytes    = cfg.LOG_MAX_BYTES,
        backupCount = cfg.LOG_BACKUP_COUNT,
        encoding    = "utf-8",
    )
    fh.setFormatter(_JsonFormatter())
    fh.setLevel(level)

    # ── Konsol Handler ────────────────────────────────────────────────────────
    ch = logging.StreamHandler()
    ch.setFormatter(_ColorFormatter())
    ch.setLevel(level)

    root.addHandler(fh)
    root.addHandler(ch)

    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    logging.getLogger("waitress").setLevel(logging.WARNING)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)

    logging.getLogger("torunnet").info("Loglama sistemi başlatıldı.")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"torunnet.{name}")