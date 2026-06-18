"""
TorunNet SOC — Scanner Blueprint (scanner.py)

SSE FIX v2.0 — Özet:
──────────────────────
1. "cancelled" SSE event'i eklendi:
   - scanner_engine.py'daki iptal_edildi bayrağını okur
   - Frontend'e {"status": "cancelled"} payload'u ile özel event gönderir
   - sse.js bu event'i yakalayarak arayüzü clean state'e döndürür

2. SSE stream mantığı iyileştirildi:
   - İptal: iptal_edildi=True → "cancelled" event gönder, stream'i kapat
   - Tamamlandı: yuzde>=100 ve aktif=False → "done" event gönder, stream'i kapat
   - Devam ediyor: progress event'leri gönder
   - Bağlantı kopması: "connected" event ile otomatik reconnect

3. Thread-safety:
   - Tüm durum okumaları durum_snapshot() üzerinden yapılır (RLock korumalı)

WAITRESS FIX:
- PEP 3333 standardı gereği WSGI app'in (Flask) "Connection: keep-alive" (hop-by-hop) 
  header'ı göndermesi yasaktır. Waitress'in çökmesini engellemek için bu header kaldırıldı.
"""

import re
import json
import time
import threading
import datetime as dt
from typing import Generator

from flask import Blueprint, jsonify, request, redirect, Response, stream_with_context, session

from app.routes.auth import giris_gerekli
from app.core.scanner_engine import ScannerMotoru, tarama_durumu, durum_snapshot
from config import Config
from logging_setup import get_logger

scanner_bp = Blueprint("scanner", __name__)
logger = get_logger("scanner")

_YASAK_OPERATORLER = re.compile(r"[;&|><$\\`]")
_YASAK_ARGUMANLAR  = ["-oG", "-oN", "-oX", "127.0.0.1", "localhost", "--script-args", "-iL"]

_oto_lock = threading.Lock()
oto_ayar: dict = {
    "aktif":        False,
    "ip":           "",
    "saat":         "",
    "profil":       "",
    "son_calisma":  "",
    "tekrar":       "tek",
    "kullanici_id": 1,
}

def _oto_ayar_guncelle(**kwargs) -> None:
    with _oto_lock:
        oto_ayar.update(kwargs)

def _oto_ayar_oku() -> dict:
    with _oto_lock:
        return dict(oto_ayar)


@scanner_bp.route("/tara", methods=["POST"])
@giris_gerekli
def taramayi_baslat():
    hedef  = request.form.get("hedef_ip", "").strip()
    komut  = request.form.get("ozel_komut", "-sT -sV -T4 -n -Pn -v --open").strip()
    etiket = request.form.get("cihaz_etiketi", "").strip()

    if not hedef:
        return jsonify({"hata": "Hedef IP belirtilmedi."})
    if _YASAK_OPERATORLER.search(hedef) or _YASAK_OPERATORLER.search(komut):
        return jsonify({"hata": "Güvenlik ihlali tespit edildi."})
    for yasak in _YASAK_ARGUMANLAR:
        if yasak in komut or yasak in hedef:
            return jsonify({"hata": f"Yasaklı argüman: {yasak}"})

    komut = komut.replace("[HEDEF IP]", "").replace(hedef, "").strip()
    kullanici_id = session.get("kullanici_id", 1)

    ScannerMotoru.kuyruga_ekle(
        hedef, komut, etiket,
        kullanici_id=int(kullanici_id) if str(kullanici_id).isdigit() else 1
    )
    return jsonify({"durum": "basladi"})


@scanner_bp.route("/tarama_durum")
@giris_gerekli
def tarama_durum_getir():
    snap = durum_snapshot()
    return jsonify({
        "aktif":         snap["aktif"],
        "yuzde":         snap["yuzde"],
        "asama":         snap["asama"],
        "kuyruk_sayisi": snap["kuyruk_sayisi"],
        "sonuc_sayisi":  len(snap["sonuclar"]),
        "iptal_edildi":  snap["iptal_edildi"],
    })


@scanner_bp.route("/tarama_durdur", methods=["POST"])
@giris_gerekli
def tarama_durdur():
    ok = ScannerMotoru.durdur()
    return jsonify({"durum": "iptal_edildi" if ok else "zaten_durmus"})


def _sse_fmt(data: dict, event: str = "message") -> str:
    """SSE wire format: event + data + retry satırları."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\nretry: {Config.SSE_RETRY_MS}\n\n"


@scanner_bp.route("/tarama_stream")
@giris_gerekli
def tarama_stream():
    def _generate() -> Generator:
        son_log_len      = 0
        son_yuzde        = -1
        son_asama        = ""
        son_aktif        = None
        son_iptal        = None   # YENİ: iptal durumu takibi
        bos_sayac        = 0
        MAX_BOS          = 180    # 180 sn boşlukta idle event gönder
        son_heartbeat    = time.time()
        HEARTBEAT_ARASI  = 20
        done_gonderildi  = False
        # Stream'in kapatılması gereken durumlar için flag
        stream_kapat     = False

        try:
            # Bağlantı kuruldu sinyali
            yield _sse_fmt({"connected": True}, "connected")

            while not stream_kapat:
                snap         = durum_snapshot()
                aktif        = snap["aktif"]
                yuzde        = snap["yuzde"]
                asama        = snap["asama"]
                log          = snap["log"]
                iptal_edildi = snap["iptal_edildi"]   # YENİ: iptal bayrağı

                # ── Log delta gönder ──────────────────────────────────────────
                if len(log) != son_log_len:
                    yeni        = log[son_log_len:]
                    son_log_len = len(log)
                    yield _sse_fmt({"log": yeni}, "log")
                    bos_sayac = 0

                # ── YENİ: İptal durumu kontrolü ───────────────────────────────
                # durdur() çağrıldığında iptal_edildi=True olur.
                # Bu durumu yakaladığımızda frontend'e özel "cancelled" event'i göndeririz.
                # Bu event, sse.js'te arayüzü tam anlamıyla sıfırlar (progress bar, butonlar).
                if iptal_edildi and iptal_edildi != son_iptal:
                    son_iptal = iptal_edildi
                    if iptal_edildi:
                        logger.info("SSE: Tarama iptal edildi, 'cancelled' event gönderiliyor.")
                        yield _sse_fmt(
                            {
                                "status":  "cancelled",
                                "asama":   asama,
                                "mesaj":   "Tarama kullanıcı tarafından durduruldu.",
                            },
                            "cancelled"   # Frontend bu event tipini yakalar
                        )
                        # İptal sonrası stream'i kapatmaya gerek yok —
                        # bırak sse.js bağlantıyı reconnect etsin.
                        # Ama done_gonderildi'yi sıfırla ki sonraki tarama çalışsın.
                        done_gonderildi = False
                        bos_sayac = 0

                # ── Progress event ────────────────────────────────────────────
                # Yüzde, aşama veya aktif durumu değiştiğinde gönder
                if yuzde != son_yuzde or asama != son_asama or aktif != son_aktif:
                    son_yuzde = yuzde
                    son_asama = asama
                    son_aktif = aktif
                    yield _sse_fmt(
                        {"yuzde": round(yuzde, 1), "asama": asama, "aktif": aktif},
                        "progress",
                    )
                    bos_sayac = 0

                # ── Done event ────────────────────────────────────────────────
                # Sadece BAŞARILI tamamlanmada (yuzde==100, aktif=False, iptal değil)
                if not aktif and yuzde >= 100 and asama and not iptal_edildi:
                    if not done_gonderildi:
                        logger.info("SSE: Tarama başarıyla tamamlandı, 'done' event gönderiliyor.")
                        yield _sse_fmt(
                            {
                                "yuzde":    100,
                                "asama":    asama,
                                "sonuclar": len(snap["sonuclar"]),
                                "status":   "success",
                            },
                            "done"
                        )
                        done_gonderildi = True
                        bos_sayac = 0
                elif aktif:
                    # Yeni tarama başladı — done bayrağını sıfırla
                    done_gonderildi = False

                # ── Heartbeat ─────────────────────────────────────────────────
                su_an = time.time()
                if su_an - son_heartbeat >= HEARTBEAT_ARASI:
                    yield _sse_fmt({"heartbeat": True}, "heartbeat")
                    son_heartbeat = su_an
                    bos_sayac = 0

                # ── Idle event ────────────────────────────────────────────────
                bos_sayac += 1
                if bos_sayac >= MAX_BOS and not aktif:
                    yield _sse_fmt({"idle": True}, "idle")
                    bos_sayac = 0

                time.sleep(1.0)

        except GeneratorExit:
            # Client bağlantıyı kesti — normal durum
            pass
        except Exception as exc:
            logger.error(f"SSE stream hatası: {exc}", exc_info=True)
            try:
                yield _sse_fmt({"error": str(exc)}, "error")
            except Exception:
                pass

    return Response(
        stream_with_context(_generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":     "no-cache",
            "X-Accel-Buffering": "no",
            # "Connection": "keep-alive" SİLİNDİ: Waitress PEP 3333 Kural İhlali (Hop-By-Hop)
        }
    )


@scanner_bp.route("/oto_kaydet", methods=["POST"])
@giris_gerekli
def oto_kaydet():
    saat = request.form.get("oto_saat", "03:00").strip().replace(".", ":")
    try:
        saat = dt.datetime.strptime(saat, "%H:%M").strftime("%H:%M")
    except Exception:
        pass
    ip = request.form.get("oto_ip", "").strip()
    profil = request.form.get("oto_profil", "").strip()
    if profil.endswith(ip):
        profil = profil[:-len(ip)].strip()
    kullanici_id = session.get("kullanici_id", 1)

    _oto_ayar_guncelle(
        ip=ip, saat=saat, profil=profil, aktif=True, son_calisma="",
        tekrar=request.form.get("oto_tekrar", "tek"),
        kullanici_id=int(kullanici_id) if str(kullanici_id).isdigit() else 1
    )
    return jsonify({"durum": "basarili"})


@scanner_bp.route("/oto_iptal", methods=["POST"])
@giris_gerekli
def oto_iptal():
    _oto_ayar_guncelle(aktif=False)
    return redirect("/?sekme=TabTarama")


def _otopilot() -> None:
    while True:
        try:
            ayar = _oto_ayar_oku()
            if ayar.get("aktif"):
                su_an  = dt.datetime.now().strftime("%H:%M")
                bugun  = dt.datetime.now().strftime("%Y-%m-%d")
                if su_an == ayar.get("saat") and ayar.get("son_calisma") != bugun:
                    _oto_ayar_guncelle(son_calisma=bugun)
                    ScannerMotoru.kuyruga_ekle(
                        ayar["ip"], ayar["profil"], "Oto-Tarama",
                        kullanici_id=ayar.get("kullanici_id", 1)
                    )
                    if ayar.get("tekrar") == "tek":
                        _oto_ayar_guncelle(aktif=False)
        except Exception:
            pass
        time.sleep(10)


threading.Thread(target=_otopilot, daemon=True, name="Otopilot").start()