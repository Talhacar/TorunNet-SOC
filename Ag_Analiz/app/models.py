"""
TorunNet SOC — SQLAlchemy ORM Modelleri
v3.4 — scan_session_id eklendi: Tarama oturumu izolasyonu için.

DEĞİŞİKLİKLER v3.4:
  - Gecmis: scan_session_id kolonu ve indeksi eklendi.
    Bu kolon her tarama oturumuna UUID atanmasını ve "Güncel Tarama" 
    görünümünün sadece o oturumun verilerini göstermesini sağlar.
    Migration _migrate_schema() tarafından eski DB'lere de eklenir.
"""
import secrets
import string
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Column, Integer, String, Text, Index, DateTime, ForeignKey
)
from app.extensions import Base
from werkzeug.security import generate_password_hash, check_password_hash


# ─────────────────────────────────────────────────────────────────────────────
#  TARAMA GEÇMİŞİ
# ─────────────────────────────────────────────────────────────────────────────
class Gecmis(Base):
    __tablename__ = "gecmis"

    id              = Column(Integer, primary_key=True, autoincrement=True)
    tarih           = Column(String,  nullable=False)
    ip              = Column(String,  nullable=False, index=True)
    mac             = Column(String,  default="Bilinmiyor")
    os              = Column(String,  default="Bilinmiyor")
    port            = Column(String,  nullable=False, index=True)
    proto           = Column(String)
    servis          = Column(String)
    versiyon        = Column(Text)
    risk            = Column(String,  index=True)
    durum           = Column(String,  default="Açık", index=True)
    notlar          = Column(Text,    default="")
    etiket          = Column(String,  default="")
    tarama_tipi     = Column(String,  default="Bilinmiyor")
    # ── Kullanıcı İzolasyonu ────────────────────────────────────────────────
    kullanici_id    = Column(Integer, default=1, index=True)
    # ── YENİ v3.4: Tarama Oturumu İzolasyonu ───────────────────────────────
    # Her yeni tarama başladığında uuid4() üretilir; tüm o taramanın
    # kayıtları aynı scan_session_id ile işaretlenir.
    # Boş string → eski kayıtlar (migration sonrası varsayılan).
    scan_session_id = Column(String,  default="", index=True)

    __table_args__ = (
        Index("idx_gecmis_ip_port",       "ip", "port"),
        Index("idx_gecmis_tarih",         "tarih"),
        Index("idx_gecmis_kullanici",     "kullanici_id"),
        Index("idx_gecmis_session",       "scan_session_id"),   # YENİ
    )

    def to_dict(self) -> dict:
        return {
            "tarih":           self.tarih or "",
            "ip":              self.ip or "",
            "mac":             self.mac or "Bilinmiyor",
            "os":              self.os or "Bilinmiyor",
            "port":            self.port or "",
            "proto":           self.proto or "",
            "servis":          self.servis or "",
            "versiyon":        self.versiyon or "",
            "risk":            self.risk or "",
            "durum":           self.durum or "Açık",
            "notlar":          self.notlar or "",
            "etiket":          self.etiket or "",
            "tarama_tipi":     self.tarama_tipi or "Bilinmiyor",
            "kullanici_id":    self.kullanici_id or 1,
            "scan_session_id": self.scan_session_id or "",
        }


# ─────────────────────────────────────────────────────────────────────────────
#  CİHAZ ENVANTERİ
# ─────────────────────────────────────────────────────────────────────────────
class Envanter(Base):
    __tablename__ = "envanter"

    id     = Column(Integer, primary_key=True, autoincrement=True)
    ip     = Column(String,  nullable=False, unique=True, index=True)
    mac    = Column(String,  default="Manuel Kayıt")
    os     = Column(String,  default="Bilinmiyor")
    tarih  = Column(String)
    etiket = Column(String,  default="")

    def to_dict(self, kaynak: Optional[str] = None) -> dict:
        return {
            "ip":     self.ip or "",
            "mac":    self.mac or "Manuel Kayıt",
            "os":     self.os or "Bilinmiyor",
            "tarih":  self.tarih or "",
            "etiket": self.etiket or "",
            "kaynak": kaynak,
        }


# ─────────────────────────────────────────────────────────────────────────────
#  KULLANICI (Zero-Trust IAM)
# ─────────────────────────────────────────────────────────────────────────────
class Kullanici(Base):
    __tablename__ = "kullanicilar"

    id            = Column(Integer, primary_key=True, autoincrement=True)
    kullanici_adi = Column(String,  nullable=False, unique=True, index=True)
    sifre_hash    = Column(String,  nullable=False)
    rol           = Column(String,  default="kullanici")

    def verify_password(self, plain: str) -> bool:
        try:
            return check_password_hash(self.sifre_hash, plain)
        except Exception:
            return False

    def set_password(self, plain: str) -> None:
        self.sifre_hash = generate_password_hash(plain)

    def to_dict(self) -> dict:
        return {
            "id":            self.id,
            "kullanici_adi": self.kullanici_adi,
            "rol":           self.rol,
        }


# ─────────────────────────────────────────────────────────────────────────────
#  KALICI GÖREV KUYRUGU
# ─────────────────────────────────────────────────────────────────────────────
class GorevKuyrugu(Base):
    __tablename__ = "gorev_kuyrugu"

    id           = Column(Integer, primary_key=True, autoincrement=True)
    hedef_ip     = Column(String,  nullable=False)
    komut        = Column(Text,    nullable=False)
    etiket       = Column(String,  default="")
    durum        = Column(String,  default="bekliyor", index=True)
    olusturma_t  = Column(String)
    baslama_t    = Column(String)
    bitis_t      = Column(String)
    kullanici_id = Column(Integer, default=1, index=True)