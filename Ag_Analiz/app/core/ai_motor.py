"""
TorunNet SOC — Yapay Zeka Motoru v3.0 (SSL Bypasslı)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Sağlayıcı  : Google AI Studio — Gemini API
"""

import json
import re
import threading
import urllib.error
import urllib.request
import ssl
import html as _html_mod
import logging
from typing import Optional

from config import Config

logger = logging.getLogger(__name__)

_api_lock = threading.RLock()

_GEMINI_URL = (
    "https://generativelanguage.googleapis.com"
    "/v1beta/models/{model}:generateContent?key={key}"
)

_ERR_NO_KEY = (
    "<span style='color:#F59E0B; font-weight:600;'>"
    "⚠️ <b>Gemini API Anahtarı Eksik.</b><br>"
    "Lütfen <code>.env</code> dosyasına <code>GEMINI_API_KEY=...</code> satırını ekleyin.<br>"
    "Ücretsiz anahtar: "
    "<a href='https://aistudio.google.com/app/apikey' target='_blank' "
    "style='color:#F59E0B;'>aistudio.google.com</a>"
    "</span>"
)

def _html_hata(baslik: str, detay: str = "") -> str:
    baslik_safe = _html_mod.escape(baslik)
    detay_safe  = _html_mod.escape(detay[:400]) if detay else ""
    detay_html  = f"<br><i style='font-size:11px; color:#FCA5A5;'>{detay_safe}</i>" if detay_safe else ""
    return (
        f"<span style='color:#EF4444; font-weight:600 Triton;'>"
        f"❌ {baslik_safe}{detay_html}"
        f"</span>"
    )

def _api_key_gecerli() -> bool:
    key: str = getattr(Config, "GEMINI_API_KEY", "") or ""
    return bool(key.strip()) and len(key.strip()) >= 20

def _markdown_temizle(metin: str) -> str:
    metin = re.sub(r"```[\w]*\n?", "", metin)
    metin = re.sub(r"```",          "", metin)
    metin = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", metin, flags=re.DOTALL)
    metin = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", metin)
    metin = re.sub(r"^#{1,6}\s+(.+)$", r"<b>\1</b><br>", metin, flags=re.MULTILINE)
    metin = re.sub(r"^[-=]{3,}\s*$", "<br>", metin, flags=re.MULTILINE)
    metin = re.sub(r"\n{3,}", "\n\n", metin)
    return metin.strip()

def _gemini_sor(prompt: str, timeout: int = 45, sicaklik: float = 0.7) -> str:
    if not _api_key_gecerli():
        return _ERR_NO_KEY

    key   = Config.GEMINI_API_KEY.strip()
    model = getattr(Config, "GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url   = _GEMINI_URL.format(model=model, key=key)

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": sicaklik, "topP": 0.95, "topK": 40},
        "safetySettings": [
            {"category": "HARM_CATEGORY_HARASSMENT",        "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_HATE_SPEECH",       "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_SEXUALLY_EXPLICIT", "threshold": "BLOCK_NONE"},
            {"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "threshold": "BLOCK_NONE"},
        ],
    }

    req = urllib.request.Request(
        url,
        data    = json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers = {"Content-Type": "application/json", "User-Agent": "TorunNet-SOC/3.0"},
        method  = "POST",
    )

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    with _api_lock:
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw    = resp.read().decode("utf-8")
                result = json.loads(raw)

        except urllib.error.HTTPError as exc:
            hata_govde = ""
            try:
                hata_govde = exc.read().decode("utf-8")
                hata_json  = json.loads(hata_govde)
                hata_mesaj = hata_json.get("error", {}).get("message", hata_govde)
            except Exception:
                hata_mesaj = hata_govde or str(exc)

            if exc.code == 400: return _html_hata("Gemini API: Geçersiz istek (400).", "Formatı kontrol edin.")
            if exc.code in (401, 403): return _html_hata("Gemini API: Yetkilendirme hatası (401/403).", "API anahtarı geçersiz.")
            if exc.code == 429: return _html_hata("Gemini API: İstek limiti aşıldı (429).", "Birkaç dakika bekleyin.")
            if exc.code == 503: return _html_hata("Gemini API: Servis kullanılamıyor (503).", "Google sunucuları yoğun.")
            return _html_hata(f"Gemini API HTTP hatası ({exc.code}).", hata_mesaj[:300])

        except urllib.error.URLError as exc:
            return _html_hata("Gemini'ye bağlanılamadı (Güvenlik Duvarı veya İnternet).", str(exc.reason))
        except TimeoutError:
            return _html_hata(f"Gemini yanıt vermedi ({timeout} sn).", "Sunucu meşgul olabilir.")
        except Exception as exc:
            return _html_hata("Beklenmeyen hata.", str(exc)[:200])

    try:
        candidates = result.get("candidates", [])
        if not candidates:
            blocked = result.get("promptFeedback", {}).get("blockReason", "")
            if blocked: return _html_hata("İçerik filtresi devreye girdi.", f"Sebep: {blocked}")
            return _html_hata("Gemini boş yanıt döndürdü.")

        cevap = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "").strip()
        if not cevap: return _html_hata("Gemini boş metin döndürdü.")
        return _markdown_temizle(cevap)

    except Exception as exc:
        return _html_hata("Gemini yanıtı çözümlenemedi.", str(exc))

class YapayZekaMotoru:
    @staticmethod
    def analiz_et(port: Optional[str], servis: Optional[str], versiyon: Optional[str]) -> str:
        port     = str(port   or "Bilinmiyor").strip()
        servis   = str(servis or "Bilinmiyor").strip()
        versiyon = str(versiyon or "Bilinmiyor").strip()

        prompt = f"""Sen Bilgisayar Programcılığı bölümü 2. sınıf öğrencisisin ve şu an IT departmanında staj yapıyorsun.
Üniversitedeki hocana sunmak üzere aşağıdaki ağ taraması bulgusunu analiz et:
- Açık Port: {port} | Tespit Edilen Servis: {servis} | Versiyon: {versiyon}

Çok aşırı profesyonel kurumsal jargona girmeden, bir öğrencinin yazabileceği seviyede, anlaşılır bir dille şu formatta Türkçe yanıt ver:
<b>1. Zafiyet Analizi ve Risk Etkisi:</b> (Basit teknik terimlerle açıkla)
<b>2. Çözüm Adımları:</b> (Kapatmak için adımları numaralı yaz)

Sadece HTML etiketleri kullan (<b>, <i>, <br>, <ul>, <li>). Kesinlikle Markdown (```, **, #) kullanma."""
        return _gemini_sor(prompt, timeout=45, sicaklik=0.65)

    @staticmethod
    def yonetici_raporu_yaz(toplam_cihaz: int, bekleyen: int, cozuldu: int, skor: int, riskli_cihaz_detayi: str) -> str:
        prompt = f"""Sen Bilgisayar Programcılığı bölümü 2. sınıf öğrencisisin ve IT departmanında staj yapıyorsun.
Aşağıdaki verilere dayanarak üniversitedeki hocana sunulacak bir ağ tehdit raporu yaz.
Toplam Cihaz: {toplam_cihaz} | Çözüm Bekleyen: {bekleyen} | Çözülen: {cozuldu} | Skor: %{skor}
Riskli Cihazlar: {riskli_cihaz_detayi}

<b>1. Proje Özeti</b>
<b>2. Tespit Edilen Açıklar</b>
<b>3. Aksiyonlar</b> (3-5 madde)

Sadece HTML etiketleri kullan (<b>, <i>, <br>, <ul>, <li>). Kesinlikle Markdown (
```, **, #) kullanma. Dil anlaşılır olsun."""
        return _gemini_sor(prompt, timeout=60, sicaklik=0.6)