"""
TorunNet SOC — REST API Blueprint
v5.1 — Granular Purge and Session Isolation Patched
"""
import sys
import subprocess
import ipaddress
from flask import Blueprint, jsonify, request, redirect, url_for, session as flask_session

from sqlalchemy import func

from app.routes.auth import giris_gerekli
from app.extensions import db_session
from app.models import Gecmis, Envanter
from app.core.scanner_engine import tarama_durumu
from app.core.ai_motor import YapayZekaMotoru
from logging_setup import get_logger

api_bp = Blueprint("api", __name__)
logger = get_logger("api")


@api_bp.route("/ping_at", methods=["POST"])
@giris_gerekli
def ping_at():
    ip_ham = request.form.get("ip", "").strip()
    try:
        ip = str(ipaddress.ip_address(ip_ham))
    except ValueError:
        return jsonify({"sonuc": f"Geçersiz IP: {ip_ham}"})
    try:
        param  = "-n" if sys.platform == "win32" else "-c"
        enc    = "cp1254" if sys.platform == "win32" else "utf-8"
        output = subprocess.check_output(
            ["ping", param, "4", ip],
            text=True, timeout=15, encoding=enc, errors="ignore",
        )
        return jsonify({"sonuc": output})
    except subprocess.TimeoutExpired:
        return jsonify({"sonuc": f"Zaman aşımı: {ip}"})
    except Exception as exc:
        logger.warning(f"ping_at hatası: {exc}")
        return jsonify({"sonuc": str(exc)})


@api_bp.route("/arsivden_yukle", methods=["POST"])
@giris_gerekli
def arsivden_yukle():
    ip = request.form.get("ip", "").strip()
    try:
        alt_sorgu = (
            db_session.query(func.max(Gecmis.id))
            .group_by(Gecmis.ip, Gecmis.port, Gecmis.versiyon)
            .subquery()
        )
        kayitlar = (
            db_session.query(Gecmis)
            .filter(
                Gecmis.id.in_(alt_sorgu),
                func.trim(Gecmis.ip) == ip,
            )
            .order_by(Gecmis.id.asc())
            .all()
        )

        if kayitlar:
            paket = {
                "ip":     ip,
                "mac":    kayitlar[0].mac or "Bilinmiyor",
                "os":     kayitlar[0].os  or "Bilinmiyor",
                "etiket": kayitlar[0].etiket or "",
                "aktif":  True,
                "bulgular": [
                    k.to_dict()
                    for k in kayitlar
                    if k.port != "---" or k.servis == "Cihaz Aktif"
                ],
            }
            tarama_durumu["sonuclar"] = [paket]
        else:
            tarama_durumu["sonuclar"] = []

        tarama_durumu["log"] = f">> [SİSTEM] {ip} arşivden yüklendi.\n"
        return jsonify({"durum": "basarili"})

    except Exception as exc:
        logger.error(f"arsivden_yukle hatası: {exc}", exc_info=True)
        return jsonify({"hata": str(exc)})


@api_bp.route("/durum_guncelle", methods=["POST"])
@giris_gerekli
def durum_guncelle():
    ip       = request.form.get("modal_ip", "")
    port     = request.form.get("modal_port", "")
    y_durum  = request.form.get("modal_durum", "Açık")
    y_not    = request.form.get("modal_not", "").strip()
    y_risk   = request.form.get("modal_risk")
    y_etiket = request.form.get("modal_etiket")

    uid = flask_session.get("kullanici_id")
    rol = flask_session.get("rol", "kullanici")

    try:
        from datetime import datetime
        zaman       = datetime.now().strftime("%Y-%m-%d %H:%M")
        muhurlu_not = f"[{zaman}] {y_not}" if y_not else f"[{zaman}] Kayıt güncellendi."

        sorgu = db_session.query(Gecmis).filter_by(ip=ip, port=port)
        if rol != "admin":
            sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

        kayitlar = sorgu.all()
        for k in kayitlar:
            k.durum  = y_durum
            k.notlar = muhurlu_not
            if y_risk is not None:
                k.risk = y_risk
            if y_etiket is not None:
                k.etiket = y_etiket
        db_session.commit()

    except Exception as exc:
        db_session.rollback()
        logger.error(f"durum_guncelle hatası: {exc}", exc_info=True)

    return redirect("/?sekme=TabArsiv")


@api_bp.route("/kayit_sil", methods=["POST"])
@giris_gerekli
def kayit_sil():
    ip       = request.form.get("ip", "")
    port     = request.form.get("port", "")
    versiyon = request.form.get("versiyon", "")

    if ip and port and versiyon:
        try:
            uid = flask_session.get("kullanici_id")
            rol = flask_session.get("rol", "kullanici")

            sorgu = db_session.query(Gecmis).filter_by(ip=ip, port=port, versiyon=versiyon)
            if rol != "admin":
                sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

            sorgu.delete(synchronize_session=False)
            db_session.commit()
            return jsonify({"durum": "basarili"})
        except Exception as exc:
            db_session.rollback()
            logger.error(f"kayit_sil hatası: {exc}", exc_info=True)
            return jsonify({"hata": str(exc)}), 500

    return jsonify({"hata": "Eksik parametre"}), 400


@api_bp.route("/toplu_guncelle", methods=["POST"])
@giris_gerekli
def toplu_guncelle():
    try:
        veri     = request.get_json(force=True)
        kayitlar = veri.get("kayitlar", [])
        y_durum  = veri.get("durum",  "DEGISMEZ")
        y_risk   = veri.get("risk",   "DEGISMEZ")
        y_etiket = veri.get("etiket", "DEGISMEZ")
        y_not    = veri.get("notlar", "").strip()

        from datetime import datetime

        zaman = datetime.now().strftime("%Y-%m-%d %H:%M")
        uid   = flask_session.get("kullanici_id")
        rol   = flask_session.get("rol", "kullanici")

        for k in kayitlar:
            sorgu = db_session.query(Gecmis).filter_by(ip=k["ip"], port=k["port"])
            if rol != "admin":
                sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

            for obj in sorgu.all():
                if y_durum  != "DEGISMEZ":
                    obj.durum = y_durum
                if y_risk   != "DEGISMEZ":
                    obj.risk = y_risk
                if y_etiket == "TEMIZLE":
                    obj.etiket = ""
                elif y_etiket != "DEGISMEZ":
                    obj.etiket = y_etiket
                if y_not:
                    obj.notlar = f"[{zaman}] {y_not}"

        db_session.commit()
        return jsonify({"durum": "basarili"})

    except Exception as exc:
        db_session.rollback()
        logger.error(f"toplu_guncelle hatası: {exc}", exc_info=True)
        return jsonify({"hata": str(exc)}), 500


@api_bp.route("/ai_analiz", methods=["POST"])
@giris_gerekli
def ai_analiz():
    port     = request.form.get("port",     "-")
    servis   = request.form.get("servis",   "-")
    versiyon = request.form.get("versiyon", "-")
    try:
        cevap = YapayZekaMotoru.analiz_et(port, servis, versiyon)
        return jsonify({"cevap": cevap})
    except Exception as exc:
        logger.error(f"AI Analiz hatası: {exc}")
        hata_mesaji = (
            "<div style='padding:12px; background:rgba(239,68,68,0.1); border-left:4px solid var(--danger); border-radius:6px; margin-top:10px;'>"
            "<strong style='color:var(--danger);'>⚠️ Yapay Zeka Sunucusuna Ulaşılamadı</strong><br>"
            "<span style='font-size:12.5px; color:var(--text-muted); display:block; margin-top:5px;'>"
            "İnternet bağlantısı kopmuş veya AI kota limitine takılmış olabilir. Lütfen yukarıdaki manuel operasyonel adımları uygulayın."
            "</span></div>"
        )
        return jsonify({"cevap": hata_mesaji})


@api_bp.route("/ai_rapor_uret")
@giris_gerekli
def ai_rapor_uret():
    try:
        from app.routes.dashboard import _ozet_getir, _riskli_cihazlar
        cihaz, bekleyen, cozuldu, kabul, skor = _ozet_getir()
        riskli = _riskli_cihazlar()

        detay = ""
        for r in riskli:
            detay += (
                f"- {r['ip']} ({r['os']}): "
                f"{r['tehlike_sayisi']} Kritik, {r['kritik_sayisi']} Yüksek Risk\n"
            )

        rapor = YapayZekaMotoru.yonetici_raporu_yaz(cihaz, bekleyen, cozuldu, skor, detay)
        return jsonify({"rapor": rapor})
    except Exception as exc:
        logger.error(f"AI Rapor hatası: {exc}", exc_info=True)
        return jsonify({"rapor": "Rapor oluşturulurken hata oluştu."})


@api_bp.route("/ag_dedektifi")
@giris_gerekli
def ag_dedektifi():
    try:
        ips = [r[0] for r in db_session.query(Gecmis.ip).distinct().all()]
        degisimler = []

        for ip in ips:
            tarihler = [
                r[0] for r in db_session.query(Gecmis.tarih)
                .filter(Gecmis.ip == ip)
                .distinct()
                .order_by(Gecmis.tarih.desc())
                .limit(2)
                .all()
            ]
            
            if len(tarihler) < 2:
                continue
                
            son_portlar = set(
                db_session.query(Gecmis.port, Gecmis.servis)
                .filter(Gecmis.ip == ip, Gecmis.tarih == tarihler[0], Gecmis.port != '---')
                .all()
            )
            once_portlar = set(
                db_session.query(Gecmis.port, Gecmis.servis)
                .filter(Gecmis.ip == ip, Gecmis.tarih == tarihler[1], Gecmis.port != '---')
                .all()
            )
            
            yeni = son_portlar - once_portlar
            kapanan = once_portlar - son_portlar
            
            if yeni or kapanan:
                degisimler.append({
                    "ip": ip,
                    "yeni_portlar": [{"port": p[0], "servis": p[1]} for p in yeni],
                    "kapanan_portlar": [{"port": p[0], "servis": p[1]} for p in kapanan]
                })

        return jsonify({"degisimler": degisimler})

    except Exception as exc:
        logger.error(f"Ağ Dedektifi hatası: {exc}", exc_info=True)
        return jsonify({"hata": str(exc)}), 500


# ── YENİ: GRUP TABANLI ARŞİV SİLME KAPISI ──
@api_bp.route("/grup_sil", methods=["POST"])
@giris_gerekli
def grup_sil():
    try:
        veri = request.get_json(force=True)
        grup_adi = veri.get("etiket")
        if not grup_adi:
            return jsonify({"basari": False, "hata": "Grup adı boş olamaz."})

        uid = flask_session.get("kullanici_id")
        rol = flask_session.get("rol", "kullanici")

        sorgu = db_session.query(Gecmis).filter_by(etiket=grup_adi)
        if rol != "admin":
            sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

        silinen_adet = sorgu.delete(synchronize_session=False)
        db_session.commit()
        return jsonify({"basari": True, "silinen": silinen_adet})
    except Exception as exc:
        db_session.rollback()
        logger.error(f"grup_sil API hatası: {exc}", exc_info=True)
        return jsonify({"basari": False, "hata": str(exc)}), 500


# ── YENİ: CİHAZ TABANLI ARŞİV SİLME KAPISI ──
@api_bp.route("/cihaz_arsiv_sil", methods=["POST"])
@giris_gerekli
def cihaz_arsiv_sil():
    try:
        veri = request.get_json(force=True)
        hedef_ip = veri.get("ip")
        grup_adi = veri.get("etiket")
        if not hedef_ip:
            return jsonify({"basari": False, "hata": "IP adresi eksik."})

        uid = flask_session.get("kullanici_id")
        rol = flask_session.get("rol", "kullanici")

        sorgu = db_session.query(Gecmis).filter_by(ip=hedef_ip)
        if grup_adi:
            sorgu = sorgu.filter_by(etiket=grup_adi)

        if rol != "admin":
            sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

        silinen_adet = sorgu.delete(synchronize_session=False)
        db_session.commit()
        return jsonify({"basari": True, "silinen": silinen_adet})
    except Exception as exc:
        db_session.rollback()
        logger.error(f"cihaz_arsiv_sil API hatası: {exc}", exc_info=True)
        return jsonify({"basari": False, "hata": str(exc)}), 500