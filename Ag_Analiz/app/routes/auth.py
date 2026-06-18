"""
TorunNet SOC — Authentication Blueprint
v2.0 — TorunMetal Edition

YENİ: Brute-Force Koruması eklendi.
  - Config.MAX_LOGIN_ATTEMPTS (varsayılan: 5) başarısız denemede hesap kilitlenir.
  - Config.LOCKOUT_MINUTES (varsayılan: 10) dakika sonra kilit açılır.
  - Kilit mekanizması; IP bazlı değil kullanıcı adı bazlıdır (dictionary attacks için).
  - Sayaçlar sunucu-hafızasında tutulur (restart'ta sıfırlanır — üretim için Redis önerilir).
"""
import logging
import threading
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, flash, redirect, render_template,
    request, session, url_for,
)
from werkzeug.security import generate_password_hash

from app.extensions import db_session
from app.models import Kullanici
from config import Config
from logging_setup import get_logger

auth_bp = Blueprint("auth", __name__)
logger  = get_logger("auth")


# ── Brute-Force Koruma Mekanizması ────────────────────────────────────────────
#
# Yapı: { "kullanici_adi": {"denemeler": int, "kilit_bitis": datetime | None} }
#
_bf_lock: threading.Lock = threading.Lock()
_bf_kayit: dict = {}


def _bf_kontrol(kullanici_adi: str) -> tuple[bool, int]:
    """
    Kullanıcı kilitli mi kontrol eder.
    Döndürür: (kilitli_mi: bool, kalan_saniye: int)
    """
    with _bf_lock:
        kayit = _bf_kayit.get(kullanici_adi)
        if not kayit:
            return False, 0
        kilit = kayit.get("kilit_bitis")
        if kilit and datetime.now() < kilit:
            kalan = int((kilit - datetime.now()).total_seconds())
            return True, kalan
        # Kilit süresi dolmuşsa temizle
        if kilit and datetime.now() >= kilit:
            _bf_kayit.pop(kullanici_adi, None)
        return False, 0


def _bf_basarisiz_giris(kullanici_adi: str) -> None:
    """Başarısız girişi kaydeder; limit aşılırsa hesabı kilitler."""
    with _bf_lock:
        if kullanici_adi not in _bf_kayit:
            _bf_kayit[kullanici_adi] = {"denemeler": 0, "kilit_bitis": None}
        _bf_kayit[kullanici_adi]["denemeler"] += 1
        denemeler = _bf_kayit[kullanici_adi]["denemeler"]
        if denemeler >= Config.MAX_LOGIN_ATTEMPTS:
            bitis = datetime.now() + timedelta(minutes=Config.LOCKOUT_MINUTES)
            _bf_kayit[kullanici_adi]["kilit_bitis"] = bitis
            logger.warning(
                f"Brute-Force kilidi: {kullanici_adi} — "
                f"{denemeler} başarısız deneme — "
                f"{Config.LOCKOUT_MINUTES} dk kilitli — IP: {request.remote_addr}"
            )


def _bf_basarili_giris(kullanici_adi: str) -> None:
    """Başarılı girişte sayacı sıfırla."""
    with _bf_lock:
        _bf_kayit.pop(kullanici_adi, None)


# ── Decorator'ler ─────────────────────────────────────────────────────────────

def giris_gerekli(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "kullanici_id" not in session:
            flash("Lütfen önce giriş yapın.", "danger")
            return redirect(url_for("auth.giris_yap"))
        return f(*args, **kwargs)
    return decorated


def admin_gerekli(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "kullanici_id" not in session or session.get("rol") != "admin":
            flash("Bu alana girmek için Admin yetkisi gereklidir.", "danger")
            return redirect(url_for("dash.ana_sayfa"))
        return f(*args, **kwargs)
    return decorated


# ── Giriş ─────────────────────────────────────────────────────────────────────

@auth_bp.route("/login", methods=["GET", "POST"])
def giris_yap():
    if "kullanici_id" in session:
        return redirect(url_for("dash.ana_sayfa"))

    if request.method == "POST":
        kullanici_adi = request.form.get("kullanici_adi", "").strip()
        sifre         = request.form.get("sifre", "")

        if not kullanici_adi or not sifre:
            return render_template("login.html", hata="Kullanıcı adı ve şifre zorunludur.", step="login")

        # ── Brute-Force Kontrolü ─────────────────────────────────────────────
        kilitli, kalan = _bf_kontrol(kullanici_adi)
        if kilitli:
            dakika = max(1, kalan // 60)
            logger.warning(
                f"Kilitli hesaba giriş denemesi: {kullanici_adi} — "
                f"IP: {request.remote_addr}"
            )
            return render_template(
                "login.html",
                hata=(
                    f"Hesap geçici olarak kilitlendi. "
                    f"Lütfen yaklaşık {dakika} dakika bekleyin."
                ),
                step="login",
            )

        try:
            kullanici = (
                db_session.query(Kullanici)
                .filter_by(kullanici_adi=kullanici_adi)
                .first()
            )

            if kullanici and kullanici.verify_password(sifre):
                # Başarılı giriş — sayacı sıfırla
                _bf_basarili_giris(kullanici_adi)

                session["kullanici_id"]  = kullanici.id
                session["kullanici_adi"] = kullanici.kullanici_adi
                session["rol"]           = kullanici.rol
                session.permanent        = True
                logger.info(f"Giriş başarılı: {kullanici_adi} — IP: {request.remote_addr}")
                flash(f"Hoş geldin, {kullanici.kullanici_adi}!", "success")
                return redirect(url_for("dash.ana_sayfa"))
            else:
                # Başarısız giriş — sayacı artır
                _bf_basarisiz_giris(kullanici_adi)
                logger.warning(
                    f"Başarısız giriş: {kullanici_adi} — IP: {request.remote_addr}"
                )
                return render_template(
                    "login.html",
                    hata="Geçersiz kullanıcı adı veya şifre.",
                    step="login",
                )

        except Exception as exc:
            logger.error(f"Giriş hatası: {exc}", exc_info=True)
            return render_template(
                "login.html",
                hata="Sistem hatası. Lütfen tekrar deneyin.",
                step="login",
            )

    return render_template("login.html", step="login")


# ── Çıkış ─────────────────────────────────────────────────────────────────────

@auth_bp.route("/logout")
def cikis_yap():
    kadi = session.get("kullanici_adi", "?")
    session.clear()
    logger.info(f"Çıkış yapıldı: {kadi}")
    flash("Güvenli bir şekilde çıkış yaptınız.", "info")
    return redirect(url_for("auth.giris_yap"))


# ── Kullanıcı Ekle ─────────────────────────────────────────────────────────────

@auth_bp.route("/kullanici_ekle", methods=["POST"])
@admin_gerekli
def kullanici_ekle():
    yeni_kadi  = request.form.get("yeni_kullanici", "").strip()
    yeni_sifre = request.form.get("yeni_sifre", "").strip()
    yeni_rol   = request.form.get("yeni_rol", "kullanici").strip()

    if not yeni_kadi or not yeni_sifre:
        flash("Kullanıcı adı ve şifre boş olamaz.", "danger")
        return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))

    if len(yeni_sifre) < 8:
        flash("Şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))

    if yeni_rol not in ("admin", "kullanici"):
        flash("Geçersiz rol.", "danger")
        return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))

    try:
        mevcut = db_session.query(Kullanici).filter_by(kullanici_adi=yeni_kadi).first()
        if mevcut:
            flash(f"'{yeni_kadi}' kullanıcısı zaten mevcut.", "danger")
        else:
            yeni = Kullanici(
                kullanici_adi=yeni_kadi,
                rol=yeni_rol,
                sifre_hash=generate_password_hash(yeni_sifre),
            )
            db_session.add(yeni)
            db_session.commit()
            logger.info(
                f"Yeni kullanıcı eklendi: {yeni_kadi} ({yeni_rol}) "
                f"— ekleyen: {session.get('kullanici_adi')}"
            )
            flash(f"'{yeni_kadi}' başarıyla eklendi.", "success")
    except Exception as exc:
        db_session.rollback()
        logger.error(f"kullanici_ekle hatası: {exc}", exc_info=True)
        flash("Kullanıcı eklenirken hata oluştu.", "danger")

    return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))


# ── Kullanıcı Sil ─────────────────────────────────────────────────────────────

@auth_bp.route("/kullanici_sil", methods=["POST"])
@admin_gerekli
def kullanici_sil():
    kid = request.form.get("kullanici_id", "")
    try:
        k = db_session.query(Kullanici).filter_by(id=kid).first()
        if not k:
            flash("Kullanıcı bulunamadı.", "danger")
        elif k.kullanici_adi == "admin":
            flash("Admin hesabı silinemez.", "danger")
        else:
            db_session.delete(k)
            db_session.commit()
            logger.info(
                f"Kullanıcı silindi: {k.kullanici_adi} "
                f"— silen: {session.get('kullanici_adi')}"
            )
            flash(f"'{k.kullanici_adi}' silindi.", "success")
    except Exception as exc:
        db_session.rollback()
        logger.error(f"kullanici_sil hatası: {exc}", exc_info=True)
        flash("Silme işlemi sırasında hata oluştu.", "danger")

    return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))


# ── Admin Şifre Sıfırla ───────────────────────────────────────────────────────

@auth_bp.route("/admin_sifre_sifirla", methods=["POST"])
@admin_gerekli
def admin_sifre_sifirla():
    kid        = request.form.get("kullanici_id", "")
    yeni_sifre = request.form.get("yeni_sifre", "").strip()

    if not yeni_sifre or len(yeni_sifre) < 8:
        flash("Yeni şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))

    try:
        k = db_session.query(Kullanici).filter_by(id=kid).first()
        if k:
            k.set_password(yeni_sifre)
            db_session.commit()
            logger.info(
                f"Şifre sıfırlandı: {k.kullanici_adi} "
                f"— işlemi yapan: {session.get('kullanici_adi')}"
            )
            flash(f"'{k.kullanici_adi}' şifresi güncellendi.", "success")
        else:
            flash("Kullanıcı bulunamadı.", "danger")
    except Exception as exc:
        db_session.rollback()
        logger.error(f"admin_sifre_sifirla hatası: {exc}", exc_info=True)
        flash("Şifre güncellenirken hata oluştu.", "danger")

    return redirect(url_for("dash.ana_sayfa", sekme="TabKullanici"))


# ── Profil Güncelle ───────────────────────────────────────────────────────────

@auth_bp.route("/profil_guncelle", methods=["POST"])
@giris_gerekli
def profil_guncelle():
    eski_sifre = request.form.get("eski_sifre", "")
    yeni_sifre = request.form.get("yeni_sifre", "").strip()

    if not yeni_sifre or len(yeni_sifre) < 8:
        flash("Yeni şifre en az 8 karakter olmalıdır.", "danger")
        return redirect(url_for("dash.ana_sayfa"))

    try:
        k = db_session.query(Kullanici).filter_by(id=session.get("kullanici_id")).first()
        if k and k.verify_password(eski_sifre):
            k.set_password(yeni_sifre)
            db_session.commit()
            logger.info(f"Profil güncellendi: {k.kullanici_adi}")
            flash("Şifreniz başarıyla güncellendi.", "success")
        else:
            flash("Eski şifre hatalı.", "danger")
    except Exception as exc:
        db_session.rollback()
        logger.error(f"profil_guncelle hatası: {exc}", exc_info=True)
        flash("Güncelleme sırasında hata oluştu.", "danger")

    return redirect(url_for("dash.ana_sayfa"))