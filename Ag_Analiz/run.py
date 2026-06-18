"""
TorunNet SOC -- Production Baslat
Waitress WSGI sunucusu ile calisir. Flask dev server KESINLIKLE kullanilmaz.
Calistir: python run.py
"""

import os as _os
_BASE = _os.path.abspath(_os.path.dirname(__file__))
_os.makedirs(_os.path.join(_BASE, "logs"),     exist_ok=True)
_os.makedirs(_os.path.join(_BASE, "instance"), exist_ok=True)
del _os, _BASE 
import sys
import logging
import socket
from datetime import datetime

# Windows konsolunda UTF-8 zorla (emoji/Turkce karakter sorunu engellemek icin)
if sys.stdout.encoding and sys.stdout.encoding.upper() not in ("UTF-8", "UTF8"):
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                                  errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8",
                                  errors="replace")

# ── Loglama sistemini en başta kur ───────────────────────────────────────────
from logging_setup import setup_logging, get_logger
from config import Config

setup_logging(Config)
logger = get_logger("startup")

# ── Gürültülü 3. parti logları sustur ────────────────────────────────────────
logging.getLogger("werkzeug").setLevel(logging.ERROR)
logging.getLogger("waitress").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine").setLevel(logging.ERROR)
logging.getLogger("sqlalchemy.pool").setLevel(logging.ERROR)
logging.getLogger("urllib3").setLevel(logging.ERROR)


def _yerel_ip() -> str:
    """Sunucunun LAN IP adresini tespit eder."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def _hata_logla(mesaj: str):
    """Kritik sistem çökmelerini doğrudan kök dizindeki sistem_hatasi.log dosyasına yazar."""
    try:
        with open("sistem_hatasi.log", "a", encoding="utf-8") as f:
            f.write(f"\n[KRITIK HATA] - {datetime.now().strftime('%d.%m.%Y %H:%M:%S')}\n")
            f.write(f"DETAY: {mesaj}\n")
            import traceback
            f.write("Traceback (Kod Hatasi Detayi):\n")
            f.write(traceback.format_exc())
            f.write("-" * 60 + "\n")
    except Exception:
        pass


def main():
    try:
        # ── Flask uygulamasını oluştur ────────────────────────────────────────────
        try:
            from app import create_app
            app = create_app(Config)
        except Exception as exc:
            logger.critical(f"Uygulama oluşturulamadı: {exc}", exc_info=True)
            _hata_logla(f"Uygulama (Flask) oluşturulamadı: {exc}\nMuhtemel Neden: Veritabanı yapılandırma hatası veya eksik paket.")
            sys.exit(1)

        # ── Arka plan tarama motorunu başlat ─────────────────────────────────────
        try:
            from app.core.scanner_engine import ScannerMotoru
            ScannerMotoru.baslat()
            logger.info("Tarama motoru başlatıldı.")
        except Exception as exc:
            logger.error(f"Tarama motoru başlatılamadı: {exc}", exc_info=True)
            _hata_logla(f"Tarama motoru başlatılamadı: {exc}")

        # ── Sunucu bilgilerini logla ve konsola yaz ───────────────────────────────
        host    = Config.WAITRESS_HOST
        port    = Config.WAITRESS_PORT
        threads = Config.WAITRESS_THREADS
        lan_ip  = _yerel_ip()
        zaman   = datetime.now().strftime("%d.%m.%Y %H:%M")

        ayrac = "=" * 55
        print(f"\n{ayrac}")
        print(f"  TorunNet SOC | Kurumsal Guvenlik Paneli")
        print(f"  Tarih: {zaman}")
        print(f"{ayrac}")
        print(f"  [OK] Sunucu aktif -- Waitress WSGI ({threads} thread)")
        print(f"  [*]  Bu bilgisayardan   : http://127.0.0.1:{port}")
        print(f"  [*]  Agdaki diger PC'ler: http://{lan_ip}:{port}")
        print(f"{ayrac}")
        print(f"  Durdurmak icin: Ctrl + C")
        print(f"{ayrac}\n")

        logger.info(
            f"Waitress başlatıldı — "
            f"http://{lan_ip}:{port}  |  "
            f"threads={threads}"
        )

        # ── Waitress ile sun ──────────────────────────────────────────────────────
        try:
            from waitress import serve
            serve(
                app,
                host=host,
                port=port,
                threads=threads,
                channel_timeout=120,
                cleanup_interval=30,
                connection_limit=200,
            )
        except KeyboardInterrupt:
            logger.info("Kullanıcı tarafından durduruldu (Ctrl+C).")
            print("\n[TorunNet] Sunucu kapatıldı.\n")
        except Exception as exc:
            logger.critical(f"Sunucu hatası: {exc}", exc_info=True)
            _hata_logla(f"Sunucu (Waitress) başlatılamadı: {exc}\nMuhtemel Neden: {port} portu başka bir uygulama tarafından kullanılıyor veya erişim engellendi.")
            sys.exit(1)

    except Exception as genel_exc:
        _hata_logla(f"Beklenmeyen Kritik Hata: {genel_exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()