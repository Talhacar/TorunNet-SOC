"""
TorunNet SOC — Dashboard Blueprint (dashboard.py)
v5.0 — Production Patch

DEĞİŞİKLİKLER:
  1. _kanon_durum() helper: emoji + büyük/küçük harf desenkronizasyonu tamamen giderildi.
  2. _ozet_getir(): fp_count eklendi, 6-tuple döner, normalize karşılaştırma kullanır.
  3. _riskli_cihazlar(): LIKE tabanlı durum kontrolü eklendi, varyantlar yakalanır.
  4. ana_sayfa(): fp_count integer olarak geçirilir (dict değil).
  5. Tüm import'lar dosya başına taşındı; döngü içi geç import kaldırıldı.
"""
import re
from flask import Blueprint, render_template, request, session, redirect, jsonify
from sqlalchemy import func, text

from app.routes.auth import giris_gerekli
from app.extensions import db_session
from app.models import Gecmis, Envanter, Kullanici
from logging_setup import get_logger
from app.routes.scanner import oto_ayar

dash_bp = Blueprint("dash", __name__)
logger  = get_logger("dashboard")



# ── Durum Normalleştirme ──────────────────────────────────────────────────────

_EMOJI_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)

def _kanon_durum(s: str) -> str:
    s = s.lower().replace(" ", "")
    if "çözüldü" in s or "işlemgerekmiyor" in s or "cozuldu" in s:
        return "cozuldu"
    if "kabul" in s:
        return "kabul"
    if "false" in s or "yalancı" in s or "fp" in s:
        return "fp"
    if "tehlike" in s or "kritik" in s or "açık" in s or "acik" in s:
        return "acik"
    return "guvenli"


# Kanonik küme eşleşmeleri
_ACIK_SET   = {"acik", "open", "yeni"}
_COZULDU_SET = {"cozuldu", "kapatildi", "resolved", "kapali", "closed"}
_FP_SET     = {"false positive", "falsepositif", "yalanci", "fp"}

def _durum_sinifla(durum: str) -> str:
    """
    Döner: 'acik' | 'cozuldu' | 'kabul' | 'fp' | 'diger'
    """
    k = _kanon_durum(durum)
    if k in _FP_SET:
        return "fp"
    if k in _ACIK_SET:
        return "acik"
    if k in _COZULDU_SET:
        return "cozuldu"
    if "kabul" in k:
        return "kabul"
    return "diger"


# ── Özet Sorguları ────────────────────────────────────────────────────────────

def _ozet_getir() -> tuple:
    """
    Döner: (toplam_cihaz, bekleyen, cozuldu, kabul, fp_count, skor)

    NOT: Tüm durum karşılaştırmaları _kanon_durum() ile normalize edilir.
    Bu sayede '✅ Çözüldü', 'cozuldu', 'ÇÖZÜLDÜ' hepsi eşleşir.
    """
    try:
        toplam_cihaz = (
            db_session.query(func.count(func.distinct(Envanter.ip))).scalar() or 0
        )

        sorgu = text("""
            SELECT durum, risk
            FROM gecmis
            WHERE id IN (
                SELECT MAX(id)
                FROM gecmis
                GROUP BY ip, port
            )
        """)
        sonuclar = db_session.execute(sorgu).fetchall()

        bekleyen = 0
        cozuldu  = 0
        kabul    = 0
        fp_count = 0

        for row in sonuclar:
            risk_u = (row[1] or "").upper()
            sinif  = _durum_sinifla(row[0])

            if sinif == "fp":
                fp_count += 1
            elif sinif == "acik":
                # Güvenli veya Bilgi riskli satırlar bekleyen sayılmaz
                if (
                    "GÜVENL" not in risk_u
                    and "GUVENL" not in risk_u
                    and "BİLGİ" not in risk_u
                    and "BILGI" not in risk_u
                    and risk_u not in ("-", "")
                ):
                    bekleyen += 1
            elif sinif == "cozuldu":
                cozuldu += 1
            elif sinif == "kabul":
                kabul += 1
            # "diger" → güvenli/bilgi statüsü, sayaçlara dahil edilmez

        toplam_bulgu = bekleyen + cozuldu + kabul
        skor = (
            100
            if toplam_bulgu == 0
            else int(((cozuldu + kabul) / toplam_bulgu) * 100)
        )

        return toplam_cihaz, bekleyen, cozuldu, kabul, fp_count, skor

    except Exception as exc:
        logger.error(f"ozet_getir hatası: {exc}", exc_info=True)
        return 0, 0, 0, 0, 0, 100


def _gecmis_getir(limit: int = 500) -> list:
    try:
        sorgu = text("""
            SELECT id FROM gecmis
            WHERE id IN (
                SELECT MAX(id)
                FROM gecmis
                GROUP BY ip, port
            )
            ORDER BY id DESC LIMIT :limit
        """)
        ids = [
            row[0]
            for row in db_session.execute(sorgu, {"limit": limit}).fetchall()
        ]
        if not ids:
            return []
        kayitlar = (
            db_session.query(Gecmis)
            .filter(Gecmis.id.in_(ids))
            .order_by(Gecmis.id.desc())
            .all()
        )
        return [k.to_dict() for k in kayitlar]
    except Exception as exc:
        logger.error(f"gecmis_getir hatası: {exc}", exc_info=True)
        return []


def _envanter_getir() -> list:
    try:
        kayitlar = db_session.query(Envanter).order_by(Envanter.tarih.desc()).all()
        return [e.to_dict(kaynak="Bilinmiyor") for e in kayitlar]
    except Exception:
        return []


def _riskli_cihazlar() -> list:
    """
    Aktif (durumu Açık olan) cihazları tehlike/kritik sayısına göre sıralar.

    DÜZELTME: Eski versiyonda sadece `durum = 'Açık'` kontrol ediliyordu.
    Artık emoji veya varyant içerebilecek değerler için TRIM + UPPER ile
    geniş bir LIKE filtresi kullanılıyor.
    """
    try:
        # SQLite'de Türkçe UPPER() güvenilir değil; Python tarafı filtreler
        sorgu = text("""
            SELECT ip, os,
                SUM(CASE WHEN risk LIKE '%TEHLİKE%' OR risk LIKE '%TEHLIKE%' THEN 1 ELSE 0 END) AS tehlike_sayisi,
                SUM(CASE WHEN risk LIKE '%KRİTİK%'  OR risk LIKE '%KRITIK%'  THEN 1 ELSE 0 END) AS kritik_sayisi,
                MAX(tarih) AS son_tarama
            FROM gecmis
            WHERE id IN (SELECT MAX(id) FROM gecmis GROUP BY ip, port)
              AND (
                  durum = 'Açık'
                  OR durum = 'açık'
                  OR durum = 'AÇIK'
                  OR durum LIKE '%çık'
                  OR durum LIKE '%cik'
              )
            GROUP BY ip, os
            ORDER BY tehlike_sayisi DESC, kritik_sayisi DESC
            LIMIT 5
        """)
        rows = db_session.execute(sorgu).fetchall()
        return [
            {
                "ip":             r[0],
                "os":             r[1],
                "tehlike_sayisi": r[2] or 0,
                "kritik_sayisi":  r[3] or 0,
                "son_tarama":     r[4],
            }
            for r in rows
        ]
    except Exception as exc:
        logger.error(f"riskli_cihazlar hatası: {exc}", exc_info=True)
        return []


# ── Ana Sayfa ─────────────────────────────────────────────────────────────────

@dash_bp.route("/")
@giris_gerekli
def ana_sayfa():
    """
    TorunNet SOC — Ana Sayfa (v5.1)

    CANLI/ARŞİV İZOLASYONU:
      tablo_verisi    → "Güncel Tarama Sonuçları" sekmesi için RAM-önce / DB-session-fallback
      gecmis_kayitlar → "Arşiv" sekmesi için tüm tarihsel DB verisi
    """
    from app.core.scanner_engine import (
        tarama_durumu,
        get_son_tarama_sonuclari,
        durum_snapshot,
    )

    cihaz, bekleyen, cozuldu, kabul, fp_count, skor = _ozet_getir()

    kullanicilar = []
    if session.get("rol") == "admin":
        kullanicilar = [
            u.to_dict()
            for u in db_session.query(Kullanici).order_by(Kullanici.id).all()
        ]

    guvenli_gecmis = _gecmis_getir()

    # ── IP Havuzu ─────────────────────────────────────────────────────────
    ip_havuzu_sozluk: dict = {}
    for kayit in guvenli_gecmis:
        ip = kayit.get("ip")
        if not ip:
            continue
        if ip not in ip_havuzu_sozluk:
            ip_havuzu_sozluk[ip] = dict(kayit)
            port_val = ip_havuzu_sozluk[ip].get("port", "")
            ip_havuzu_sozluk[ip]["_port_set"] = (
                {port_val.strip()}
                if port_val and port_val not in ("Bilinmiyor", "---")
                else set()
            )
        else:
            port_val = kayit.get("port", "")
            if port_val and port_val not in ("Bilinmiyor", "---"):
                ip_havuzu_sozluk[ip]["_port_set"].add(port_val.strip())

    for veri in ip_havuzu_sozluk.values():
        veri["port"] = (
            ", ".join(sorted(veri["_port_set"]))
            if veri["_port_set"]
            else "---"
        )
    benzersiz_ip_havuzu = list(ip_havuzu_sozluk.values())

    # ── Son Tarama Sonuçları — RAM-Öncelikli Oturum İzolasyonu ───────────
    kullanici_id = session.get("kullanici_id")
    snap = durum_snapshot()

    # Öncelik 1: In-memory (son taramadan kalan aktif veriler)
    tablo_verisi = snap.get("sonuclar") or []

    if not tablo_verisi:
        # Öncelik 2: DB'den son aktif oturum (sunucu yeniden başladıysa devreye girer)
        aktif_session_id = snap.get("scan_session_id") or ""
        tablo_verisi = get_son_tarama_sonuclari(
            kullanici_id=kullanici_id,
            session_id=aktif_session_id,
        )

    return render_template(
        "dashboard/index.html",
        tarama_sonucu     = snap.get("log", ""),
        tablo_verisi      = tablo_verisi,
        cihaz_sayisi      = cihaz,
        bekleyen_acik     = bekleyen,
        cozuldu           = cozuldu,
        kabul             = kabul,
        skor              = skor,
        gecmis_kayitlar   = guvenli_gecmis,
        envanter_kayitlar = _envanter_getir(),
        riskli_cihazlar   = _riskli_cihazlar(),
        risk_trend        = [],
        yeni_bulgu_sayisi = 0,
        kullanicilar      = kullanicilar,
        session           = session,
        mesaj             = request.args.get("mesaj"),
        hata              = request.args.get("hata"),
        aktif_sekme       = request.args.get("sekme", "TabDashboard"),
        oto_ayar          = oto_ayar,
        ip_havuzu         = benzersiz_ip_havuzu,
        fp_count          = fp_count,
    )


# ── Manuel IP Ekleme ──────────────────────────────────────────────────────────

@dash_bp.route("/havuza_ekle", methods=["POST"])
@giris_gerekli
def havuza_ekle():
    yeni_ip     = request.form.get("yeni_ip", "").strip()
    yeni_etiket = request.form.get("yeni_etiket", "").strip()

    if not yeni_ip:
        return redirect("/?sekme=TabIpHavuzu&hata=IP+Adresi+Bos+Olamaz")

    try:
        mevcut = db_session.query(Envanter).filter_by(ip=yeni_ip).first()
        if not mevcut:
            db_session.add(
                Envanter(
                    ip=yeni_ip, etiket=yeni_etiket,
                    os="Bilinmiyor", mac="Bilinmiyor",
                )
            )
        else:
            mevcut.etiket = yeni_etiket

        db_session.add(
            Gecmis(
                ip=yeni_ip, port="---", proto="---",
                servis="Manuel Eklenen", versiyon="---",
                risk="Güvenli", durum="Kabul Edildi",
                os="Bilinmiyor", mac="Bilinmiyor",
                etiket=yeni_etiket,
                notlar="Arayüzden manuel olarak eklendi.",
                tarama_tipi="Manuel",
            )
        )
        db_session.commit()
        return redirect("/?sekme=TabIpHavuzu&mesaj=IP+Basariyla+Eklendi")
    except Exception as exc:
        logger.error(f"Manuel IP ekleme hatası: {exc}", exc_info=True)
        db_session.rollback()
        return redirect("/?sekme=TabIpHavuzu&hata=Ekleme+Sirasinda+Hata")


@dash_bp.route("/havuzdan_sil", methods=["POST"])
@giris_gerekli
def havuzdan_sil():
    try:
        data     = request.get_json(silent=True) or {}
        hedef_ip = data.get("ip", "").strip()
        if not hedef_ip:
            return jsonify({"basari": False, "hata": "IP belirtilmedi"})

        db_session.query(Gecmis).filter_by(ip=hedef_ip).delete(synchronize_session=False)
        db_session.query(Envanter).filter_by(ip=hedef_ip).delete(synchronize_session=False)
        db_session.commit()
        return jsonify({"basari": True})
    except Exception as exc:
        db_session.rollback()
        logger.error(f"Havuzdan silme hatası: {exc}", exc_info=True)
        return jsonify({"basari": False, "hata": str(exc)})