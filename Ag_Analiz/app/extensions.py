"""
TorunNet SOC — Flask Extension Singleton'ları & Veritabanı
Production seviyesinde SQLite + WAL + scoped_session.
v3.3 — kullanici_id migration eklendi; olusturulma_tarihi graceful skip.
"""
import logging
import threading

from flask_wtf.csrf import CSRFProtect
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker, scoped_session
from sqlalchemy.pool import NullPool, StaticPool
from sqlalchemy import event
from sqlalchemy.engine import Engine

logger = logging.getLogger("torunnet")

csrf    = CSRFProtect()
limiter = Limiter(key_func=get_remote_address)

_write_lock = threading.Lock()


class Base(DeclarativeBase):
    pass


db_session = None
_engine    = None


# ── Schema Migration ──────────────────────────────────────────────────────────

def _migrate_schema(engine) -> None:
    """
    Mevcut SQLite tablolarında eksik kolonları ALTER TABLE ile ekler.
    SQLAlchemy create_all() mevcut tablolara yeni kolon eklemez.

    ÖNEMLI NOTLAR:
    - "olusturulma_tarihi" kolonu eski DB'lerde olabilir; model bu kolonu
      maplemez, ORM sorgulamaz. Kalmaya devam etmesi zararsızdır.
    - "kullanici_id" yeni kolon: gecmis ve gorev_kuyrugu tablolarına eklenir.
      DEFAULT 1 — eski kayıtlar admin'e (id=1) atanır.
    """
    migrations = {
    # gecmis tablosu — scan_session_id eklendi (v3.4)
    "gecmis": [
        ("mac",             "VARCHAR DEFAULT 'Bilinmiyor'"),
        ("os",              "VARCHAR DEFAULT 'Bilinmiyor'"),
        ("etiket",          "VARCHAR DEFAULT ''"),
        ("tarama_tipi",     "VARCHAR DEFAULT 'Bilinmiyor'"),
        ("proto",           "VARCHAR"),
        ("kullanici_id",    "INTEGER DEFAULT 1"),
        # YENİ v3.4: Tarama oturumu izolasyonu
        ("scan_session_id", "VARCHAR DEFAULT ''"),
    ],
    # envanter tablosu
    "envanter": [
        ("mac",    "VARCHAR DEFAULT 'Manuel Kayit'"),
        ("os",     "VARCHAR DEFAULT 'Bilinmiyor'"),
        ("etiket", "VARCHAR DEFAULT ''"),
    ],
    # gorev_kuyrugu tablosu
    "gorev_kuyrugu": [
        ("etiket",       "VARCHAR DEFAULT ''"),
        ("olusturma_t",  "VARCHAR"),
        ("baslama_t",    "VARCHAR"),
        ("bitis_t",      "VARCHAR"),
        ("kullanici_id", "INTEGER DEFAULT 1"),
    ],
    "kullanicilar": [],
}

    with engine.connect() as conn:
        for tablo, kolonlar in migrations.items():
            if not kolonlar:
                continue
            try:
                sonuc  = conn.execute(text(f"PRAGMA table_info({tablo})"))
                mevcut = {row[1] for row in sonuc}
            except Exception:
                continue  # Tablo henuz yok, create_all halleder

            for kolon_adi, kolon_tip in kolonlar:
                if kolon_adi not in mevcut:
                    try:
                        conn.execute(text(
                            f"ALTER TABLE {tablo} ADD COLUMN {kolon_adi} {kolon_tip}"
                        ))
                        conn.commit()
                        logger.info(f"Migration: {tablo}.{kolon_adi} eklendi.")
                    except Exception as exc:
                        logger.warning(f"Migration atlandi ({tablo}.{kolon_adi}): {exc}")


# ── Engine & Session ──────────────────────────────────────────────────────────

def init_db(db_path: str, app=None) -> None:
    """
    Production SQLite yapilandirmasi:
    - WAL journal modu: esz zamanli okuma + yazma (2 PC sorunu)
    - check_same_thread=False: multi-thread Waitress uyumlu
    - timeout=30: database is locked bekleme suresi
    - StaticPool: SQLite icin en guvenli pool tipi
    - PRAGMA busy_timeout=30000: SQLite katmaninda da 30sn bekle
    """
    global db_session, _engine

    _engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={
            "check_same_thread": False,
            "timeout": 30,
        },
        poolclass=NullPool,
        echo=False,
    )

    @event.listens_for(_engine, "connect")
    def _set_pragmas(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA synchronous=NORMAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.execute("PRAGMA cache_size=-8000;")
        cur.execute("PRAGMA busy_timeout=30000;")
        cur.close()

    session_factory = sessionmaker(
        bind=_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )
    db_session = scoped_session(session_factory)
    Base.query = db_session.query_property()

    from app.models import Base as ModelBase
    ModelBase.metadata.create_all(_engine)
    _migrate_schema(_engine)

    if app:
        @app.teardown_appcontext
        def shutdown_session(exception=None):
            if db_session:
                db_session.remove()

    logger.info(f"Veritabani baslatildi: {db_path}")


def get_session():
    if db_session is None:
        raise RuntimeError("Veritabani baslatilmadi. init_db() cagirin.")
    return db_session()


def get_engine():
    return _engine


def get_write_lock() -> threading.Lock:
    return _write_lock


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA cache_size=-64000") 
        cursor.close()
    except Exception:
        pass