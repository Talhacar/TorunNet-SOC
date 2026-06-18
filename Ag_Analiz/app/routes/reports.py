"""
TorunNet SOC — Raporlama Route'ları (reports.py)
v5.0 — Production Patch

DEĞİŞİKLİKLER:
  1. excel_ice_aktar(): Artık gerçek bir restore motoru.
       - openpyxl ile satır satır okuma
       - Esnek başlık tespiti (sütun sırası değişse de çalışır)
       - IP doğrulama, tarih/durum normalleştirme
       - Toplu insert (100'lük batch), hata toleransı
       - Mevcut kayıtlara dokunmaz; sadece YOKSA ekler (UPSERT benzeri)
  2. grup_sil(): Etiket bazlı seçici silme — rol korumalı, thread-safe.
  3. cihaz_arsiv_sil(): IP + isteğe bağlı etiket bazlı seçici silme — rol korumalı.
  4. arsiv_temizle(): Değişmedi, admin-only koruması kaldı.
  5. Tüm silme operasyonları synchronize_session=False + explicit commit kullanır.
"""
import io
import re
import requests
import openpyxl
from datetime import datetime
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from flask import (
    Blueprint, send_file, Response, redirect, url_for,
    request, jsonify, session as flask_session,
)
from app.routes.auth import admin_gerekli, giris_gerekli
from app.extensions import db_session
from app.models import Gecmis
from logging_setup import get_logger

reports_bp = Blueprint("reports", __name__)
logger = get_logger("reports")

# ── Sabitler ──────────────────────────────────────────────────────────────────

_RENKLER = {
    "baslik":  "1E293B", "tehlike": "FEE2E2", "kritik":  "FEF3C7",
    "guvenli": "DCFCE7", "normal":  "FFFFFF", "cozuldu": "D1FAE5",
    "acik":    "FFE4E6",
}
_INCE = Border(
    left=Side(style="thin"),  right=Side(style="thin"),
    top=Side(style="thin"),   bottom=Side(style="thin"),
)
_HEADERS = [
    "İşlem Tarihi", "Grup/Etiket", "IP Adresi", "MAC", "İşletim Sistemi",
    "Port", "Protokol", "Servis", "Versiyon/Zafiyet", "Risk", "Durum", "Operasyon Notu",
]
_COL_WIDTHS = [18, 14, 14, 18, 22, 7, 8, 12, 28, 20, 14, 35]

# Excel başlık → Gecmis alan adı eşlemesi (küçük harf, Türkçe normalize)
_BASLIK_ESLEME = {
    "islem tarihi":      "tarih",
    "tarih":             "tarih",
    "grup/etiket":       "etiket",
    "etiket":            "etiket",
    "grup":              "etiket",
    "ip adresi":         "ip",
    "ip":                "ip",
    "mac":               "mac",
    "isletim sistemi":   "os",
    "os":                "os",
    "port":              "port",
    "protokol":          "proto",
    "proto":             "proto",
    "servis":            "servis",
    "versiyon/zafiyet":  "versiyon",
    "versiyon":          "versiyon",
    "zafiyet":           "versiyon",
    "risk":              "risk",
    "durum":             "durum",
    "operasyon notu":    "notlar",
    "notlar":            "notlar",
    "not":               "notlar",
}

_GECERLI_DURUMLAR = {"Açık", "Çözüldü", "Kabul Edildi", "False Positive"}
_IP_RE = re.compile(
    r"^((25[0-5]|2[0-4]\d|[01]?\d\d?)\.){3}(25[0-5]|2[0-4]\d|[01]?\d\d?)$"
)
_EMOJI_RE = re.compile(r"[^\w\s\./\-\:]", flags=re.UNICODE)

MAX_EXCEL_BOYUT   = 10 * 1024 * 1024   # 10 MB
BATCH_BOYUT       = 100                 # Her kaç kayıtta bir commit


# ── Yardımcı Fonksiyonlar ─────────────────────────────────────────────────────

def _baslik_kanon(s: str) -> str:
    """Excel başlık hücresini arama anahtarına çevirir."""
    if not s:
        return ""
    temiz = _EMOJI_RE.sub("", str(s)).strip().lower()
    tr_map = str.maketrans("çğışöü", "cgisou")
    return temiz.translate(tr_map)


def _hucre_str(cell) -> str:
    """Hücre değerini güvenli şekilde string'e çevirir."""
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    return str(v).strip()


def _tarih_normalize(s: str) -> str:
    """Farklı tarih formatlarını 'YYYY-MM-DD HH:MM' şeklinde döndürür."""
    if not s:
        return datetime.now().strftime("%Y-%m-%d %H:%M")
    for fmt in (
        "%Y-%m-%d %H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M",
        "%d.%m.%Y", "%d/%m/%Y %H:%M", "%d/%m/%Y",
    ):
        try:
            return datetime.strptime(s[:16], fmt[:len(s)]).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _durum_kanon(s: str) -> str:
    """Excel'den gelen durum string'ini canonical forma çevirir."""
    temiz = _EMOJI_RE.sub("", str(s or "")).strip()
    temiz_u = temiz.upper()
    if "FALSE" in temiz_u or "YALAN" in temiz_u:
        return "False Positive"
    if "KABUL" in temiz_u:
        return "Kabul Edildi"
    if any(x in temiz_u for x in ("ÇÖZÜLDÜ", "COZULDU", "RESOLVED", "KAPALI")):
        return "Çözüldü"
    if any(x in temiz_u for x in ("AÇIK", "ACIK", "OPEN")):
        return "Açık"
    return temiz if temiz else "Açık"


# ── Arşiv Temizle (Nükleer — Admin Only) ─────────────────────────────────────

@reports_bp.route("/arsiv_temizle", methods=["POST"])
@admin_gerekli
def arsiv_temizle():
    try:
        silinen = db_session.query(Gecmis).delete(synchronize_session=False)
        db_session.commit()
        logger.warning(f"Arşiv nükleer temizlik: {silinen} kayıt silindi.")
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            mesaj=f"Arşiv temizlendi. {silinen} kayıt silindi.",
        ))
    except Exception as exc:
        db_session.rollback()
        logger.error(f"arsiv_temizle hatası: {exc}", exc_info=True)
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata="Arşiv temizlenirken hata oluştu.",
        ))


# ── Granüler Silme: Grup Bazlı ────────────────────────────────────────────────

@reports_bp.route("/grup_sil", methods=["POST"])
@giris_gerekli
def grup_sil():
    """
    Belirtilen etiket/grup altındaki tüm Gecmis kayıtlarını siler.

    Yetki kuralı:
        - admin  → global yetki (tüm kullanıcıların kayıtları)
        - normal → yalnızca kendi (kullanici_id eşleşmesi zorunlu)

    Beklenen JSON gövdesi: { "etiket": "Şube-A Taraması" }
    Döner: { "basari": true, "silinen": 42 }
    """
    uid = flask_session.get("kullanici_id")
    rol = flask_session.get("rol", "kullanici")

    data   = request.get_json(silent=True) or {}
    etiket = (data.get("etiket") or "").strip()

    if not etiket:
        return jsonify({"basari": False, "hata": "Etiket parametresi boş olamaz."}), 400

    try:
        sorgu = db_session.query(Gecmis).filter(Gecmis.etiket == etiket)
        if rol != "admin":
            sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

        silinen = sorgu.delete(synchronize_session=False)
        db_session.commit()
        logger.info(f"grup_sil: etiket='{etiket}' uid={uid} rol={rol} → {silinen} kayıt silindi.")
        return jsonify({"basari": True, "silinen": silinen})

    except Exception as exc:
        db_session.rollback()
        logger.error(f"grup_sil hatası: {exc}", exc_info=True)
        return jsonify({"basari": False, "hata": str(exc)}), 500


# ── Granüler Silme: Cihaz (IP) Bazlı ─────────────────────────────────────────

@reports_bp.route("/cihaz_arsiv_sil", methods=["POST"])
@giris_gerekli
def cihaz_arsiv_sil():
    """
    Belirtilen IP adresine ait tüm Gecmis kayıtlarını siler.
    İsteğe bağlı `etiket` parametresi verilirse silme o grupla kısıtlanır.

    Yetki kuralı:
        - admin  → global yetki
        - normal → yalnızca kendi kayıtları

    Beklenen JSON: { "ip": "192.168.1.10", "etiket": "..." (opsiyonel) }
    Döner: { "basari": true, "silinen": 7 }
    """
    uid = flask_session.get("kullanici_id")
    rol = flask_session.get("rol", "kullanici")

    data   = request.get_json(silent=True) or {}
    ip     = (data.get("ip") or "").strip()
    etiket = (data.get("etiket") or "").strip()

    if not ip:
        return jsonify({"basari": False, "hata": "IP parametresi boş olamaz."}), 400

    try:
        sorgu = db_session.query(Gecmis).filter(Gecmis.ip == ip)
        if etiket:
            sorgu = sorgu.filter(Gecmis.etiket == etiket)
        if rol != "admin":
            sorgu = sorgu.filter(Gecmis.kullanici_id == uid)

        silinen = sorgu.delete(synchronize_session=False)
        db_session.commit()
        logger.info(
            f"cihaz_arsiv_sil: ip='{ip}' etiket='{etiket}' uid={uid} rol={rol} → {silinen} kayıt silindi."
        )
        return jsonify({"basari": True, "silinen": silinen})

    except Exception as exc:
        db_session.rollback()
        logger.error(f"cihaz_arsiv_sil hatası: {exc}", exc_info=True)
        return jsonify({"basari": False, "hata": str(exc)}), 500


# ── Excel İçe Aktarma (Gerçek Restore Motoru) ────────────────────────────────

@reports_bp.route("/excel_ice_aktar", methods=["POST"])
@giris_gerekli
def excel_ice_aktar():
    """
    TorunNet formatındaki (.xlsx) bir Excel raporunu okuyarak
    gecmis tablosuna geri yükler (RESTORE).

    Davranış:
        - Aynı (ip + port + tarih) kombinasyonuna sahip kayıt varsa ATLAR.
        - IP adresi geçersiz veya boş satırlar loglanır, import durdurmaz.
        - Her BATCH_BOYUT (100) kayıtta bir commit yapılır.
        - Maksimum dosya boyutu: 10 MB.
        - Başlık satırı otomatik bulunur; sütun sırasına bağımlı değildir.
    """
    # ── 1. Dosya Kontrolü ─────────────────────────────────────────────────
    if "excel_dosya" not in request.files:
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata="Dosya seçilmedi.",
        ))

    dosya = request.files["excel_dosya"]
    if not dosya.filename:
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata="Dosya seçilmedi.",
        ))

    uzanti = dosya.filename.rsplit(".", 1)[-1].lower() if "." in dosya.filename else ""
    if uzanti not in ("xlsx", "xlsm"):
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata="Yalnızca .xlsx veya .xlsm dosyaları kabul edilir.",
        ))

    icerik = dosya.read()
    if len(icerik) > MAX_EXCEL_BOYUT:
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata=f"Dosya çok büyük (maks. {MAX_EXCEL_BOYUT // 1_048_576} MB).",
        ))

    # ── 2. Workbook Yükle ─────────────────────────────────────────────────
    try:
        wb = openpyxl.load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
        ws = wb.active
    except Exception as exc:
        logger.error(f"excel_ice_aktar: Workbook açılamadı — {exc}", exc_info=True)
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata=f"Excel dosyası okunamadı: {exc}",
        ))

    # ── 3. Başlık Satırını Bul ve Sütun Haritasını Oluştur ────────────────
    # İlk 5 satırı tara; "IP Adresi" veya "IP" hücresini içeren satır = başlık.
    kolon_harita: dict[str, int] = {}   # alan_adi → kolon_indeks (0-based)
    baslik_satir = None

    for satir_idx, satir in enumerate(ws.iter_rows(max_row=5), 1):
        eslesen = {}
        for col_idx, cell in enumerate(satir):
            anahtar = _baslik_kanon(_hucre_str(cell))
            if anahtar in _BASLIK_ESLEME:
                eslesen[_BASLIK_ESLEME[anahtar]] = col_idx
        # En az IP + Port eşleşmesi varsa bu başlık satırıdır
        if "ip" in eslesen and "port" in eslesen:
            kolon_harita = eslesen
            baslik_satir = satir_idx
            break

    if not kolon_harita:
        wb.close()
        return redirect(url_for(
            "dash.ana_sayfa", sekme="TabArsiv",
            hata="Excel başlık satırı tanınamadı. TorunNet formatını kontrol edin.",
        ))

    # ── 4. Mevcut (ip, port, tarih) kombinasyonlarını önbelleğe al ────────
    # Büyük veritabanlarında N+1 yoklamasını önler.
    try:
        mevcut_set = set(
            db_session.query(Gecmis.ip, Gecmis.port, Gecmis.tarih).all()
        )
    except Exception as exc:
        logger.error(f"excel_ice_aktar: mevcut kayıtlar sorgulanamadı — {exc}")
        mevcut_set = set()

    # ── 5. Kullanıcı Bilgisi ───────────────────────────────────────────────
    uid = flask_session.get("kullanici_id", 1)

    # ── 6. Satır Satır İşle ve Toplu Ekle ────────────────────────────────
    eklenen    = 0
    atlanan    = 0
    hatali     = 0
    yeni_batch: list[Gecmis] = []

    def _kolon(satir_cells, alan_adi: str, varsayilan: str = "") -> str:
        idx = kolon_harita.get(alan_adi)
        if idx is None:
            return varsayilan
        try:
            return _hucre_str(satir_cells[idx]) or varsayilan
        except IndexError:
            return varsayilan

    def _flush():
        nonlocal eklenen
        if not yeni_batch:
            return
        try:
            db_session.bulk_save_objects(yeni_batch)
            db_session.commit()
            eklenen += len(yeni_batch)
        except Exception as exc_flush:
            db_session.rollback()
            logger.error(f"excel_ice_aktar batch commit hatası: {exc_flush}", exc_info=True)
        yeni_batch.clear()

    for satir in ws.iter_rows(min_row=baslik_satir + 1):
        try:
            ip      = _kolon(satir, "ip").strip()
            port    = _kolon(satir, "port", "---").strip() or "---"
            tarih_h = _tarih_normalize(_kolon(satir, "tarih"))

            # IP boş veya geçersizse satırı atla
            if not ip:
                atlanan += 1
                continue
            if not _IP_RE.match(ip):
                logger.debug(f"excel_ice_aktar: geçersiz IP '{ip}' atlandı.")
                atlanan += 1
                continue

            # Duplikat kontrolü
            if (ip, port, tarih_h) in mevcut_set:
                atlanan += 1
                continue

            durum_ham = _kolon(satir, "durum", "Açık")
            yeni_kayit = Gecmis(
                tarih        = tarih_h,
                ip           = ip,
                mac          = _kolon(satir, "mac", "Bilinmiyor") or "Bilinmiyor",
                os           = _kolon(satir, "os",  "Bilinmiyor") or "Bilinmiyor",
                port         = port,
                proto        = _kolon(satir, "proto", "---") or "---",
                servis       = _kolon(satir, "servis", "Bilinmiyor") or "Bilinmiyor",
                versiyon     = _kolon(satir, "versiyon", "---") or "---",
                risk         = _kolon(satir, "risk", "Güvenli") or "Güvenli",
                durum        = _durum_kanon(durum_ham),
                notlar       = _kolon(satir, "notlar", ""),
                etiket       = _kolon(satir, "etiket", ""),
                tarama_tipi  = "Excel İçe Aktarım",
                kullanici_id = uid,
            )
            yeni_batch.append(yeni_kayit)
            mevcut_set.add((ip, port, tarih_h))   # aynı dosya içi duplikat koruması

            if len(yeni_batch) >= BATCH_BOYUT:
                _flush()

        except Exception as exc_satir:
            hatali += 1
            logger.warning(f"excel_ice_aktar: satır işleme hatası — {exc_satir}")
            continue

    _flush()   # kalan kayıtları işle
    try:
        wb.close()
    except Exception:
        pass

    ozet = f"İçe aktarım tamamlandı. Eklenen: {eklenen} | Atlanan: {atlanan} | Hatalı: {hatali}"
    logger.info(f"excel_ice_aktar: {ozet} (uid={uid})")
    return redirect(url_for("dash.ana_sayfa", sekme="TabArsiv", mesaj=ozet))


# ── Excel Rapor İndir ─────────────────────────────────────────────────────────

@reports_bp.route("/rapor_indir")
@giris_gerekli
def rapor_indir():
    kayitlar = db_session.query(Gecmis).order_by(Gecmis.id.desc()).all()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Zafiyet Raporu"
    ws.append(_HEADERS)

    for i in range(1, len(_HEADERS) + 1):
        cell = ws.cell(row=1, column=i)
        cell.font      = Font(bold=True, color="FFFFFF", size=11)
        cell.fill      = PatternFill("solid", fgColor=_RENKLER["baslik"])
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border    = _INCE

    for idx, k in enumerate(kayitlar, 2):
        ws.append([
            k.tarih, k.etiket or "-", k.ip, k.mac, k.os,
            k.port, k.proto, k.servis, k.versiyon,
            k.risk, k.durum, k.notlar,
        ])
        risk_u = (k.risk or "").upper()
        if "TEHLİKE" in risk_u or "TEHLIKE" in risk_u or "CVE" in (k.versiyon or "").upper():
            fg = _RENKLER["tehlike"]
        elif "KRİTİK" in risk_u or "KRITIK" in risk_u:
            fg = _RENKLER["kritik"]
        elif "GÜVENL" in risk_u or "GUVENL" in risk_u:
            fg = _RENKLER["guvenli"]
        else:
            fg = _RENKLER["normal"]

        for ci in range(1, len(_HEADERS) + 1):
            cell = ws.cell(row=idx, column=ci)
            cell.fill      = PatternFill("solid", fgColor=fg)
            cell.border    = _INCE
            cell.alignment = Alignment(
                vertical="center", wrap_text=(ci == len(_HEADERS))
            )

        dc = ws.cell(row=idx, column=11)
        if "Çözüldü" in (k.durum or ""):
            dc.fill = PatternFill("solid", fgColor=_RENKLER["cozuldu"])
        elif k.durum == "Açık":
            dc.fill = PatternFill("solid", fgColor=_RENKLER["acik"])

    for i, w in enumerate(_COL_WIDTHS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.auto_filter.ref = f"A1:{get_column_letter(len(_HEADERS))}1"
    ws.freeze_panes    = "A2"
    ws.row_dimensions[1].height = 22

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"TorunNet_Raporu_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


# ── HTML Rapor İndir ──────────────────────────────────────────────────────────

@reports_bp.route("/html_indir")
@giris_gerekli
def html_indir():
    kayitlar = db_session.query(Gecmis).order_by(Gecmis.id.desc()).all()
    zaman    = datetime.now().strftime("%d.%m.%Y %H:%M")
    tehlike  = sum(1 for k in kayitlar if "TEHLİKE" in (k.risk or "").upper())
    kritik   = sum(1 for k in kayitlar if "KRİTİK"  in (k.risk or "").upper())
    cozuldu  = sum(1 for k in kayitlar if "özüldü" in (k.durum or ""))
    etk_ip   = len({k.ip for k in kayitlar})

    h = f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<title>TorunNet Raporu {zaman}</title>
<style>
body{{font-family:'Segoe UI',sans-serif;background:#f1f5f9;color:#0f172a;margin:0;padding:20px}}
.baslik{{background:#1e293b;color:#fff;padding:24px 30px;border-radius:12px;margin-bottom:20px;
         display:flex;justify-content:space-between;align-items:center}}
.baslik h1{{margin:0;font-size:20px}}.baslik p{{margin:0;font-size:12px;color:#94a3b8}}
.ozet{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px}}
.ok{{background:#fff;border-radius:10px;padding:18px;text-align:center;border:1px solid #e2e8f0}}
.ok .s{{font-size:32px;font-weight:900;margin:5px 0}}
.ok .l{{font-size:11px;color:#64748b;font-weight:700;text-transform:uppercase}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;
       overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.1)}}
th{{background:#334155;color:#fff;padding:11px 14px;font-size:12px;text-align:left}}
td{{padding:10px 14px;border-bottom:1px solid #e2e8f0;font-size:12px}}
tr:hover{{background:#f8fafc}}
.t{{background:#fee2e2;color:#dc2626;border-radius:4px;padding:2px 7px;font-size:11px;font-weight:700}}
.k{{background:#fef3c7;color:#d97706;border-radius:4px;padding:2px 7px;font-size:11px;font-weight:700}}
.g{{background:#dcfce7;color:#16a34a;border-radius:4px;padding:2px 7px;font-size:11px;font-weight:700}}
.dc{{color:#dc2626;font-weight:700}}.dg{{color:#16a34a;font-weight:700}}
footer{{text-align:center;color:#94a3b8;font-size:11px;margin-top:16px}}
</style></head><body>
<div class="baslik">
  <div><h1>&#128737;&#65039; TorunNet Ağ Güvenlik Raporu</h1><p>{zaman}</p></div>
  <div style="text-align:right"><div style="font-size:26px;font-weight:900">{len(kayitlar)}</div>
  <div style="font-size:11px;color:#94a3b8">TOPLAM KAYIT</div></div>
</div>
<div class="ozet">
  <div class="ok"><div class="s" style="color:#dc2626">{tehlike}</div>
    <div class="l">&#128680; Tehlike/CVE</div></div>
  <div class="ok"><div class="s" style="color:#d97706">{kritik}</div>
    <div class="l">&#9888;&#65039; Kritik</div></div>
  <div class="ok"><div class="s" style="color:#16a34a">{cozuldu}</div>
    <div class="l">&#9989; Çözüldü</div></div>
  <div class="ok"><div class="s" style="color:#0284c7">{etk_ip}</div>
    <div class="l">&#128187; Etkilenen Cihaz</div></div>
</div>
<table>
<tr><th>Tarih</th><th>Grup</th><th>IP</th><th>Port</th><th>Servis</th>
    <th>Versiyon/CVE</th><th>Risk</th><th>Durum</th><th>Not</th></tr>
"""
    for k in kayitlar:
        risk_u = (k.risk or "").upper()
        ver_u  = (k.versiyon or "").upper()
        rc = "t" if ("TEHLİKE" in risk_u or "CVE" in ver_u) else ("k" if "KRİTİK" in risk_u else "g")
        dc = "dg" if "özüldü" in (k.durum or "") else "dc"
        h += (
            f"<tr>"
            f"<td>{(k.tarih or '')[:10]}</td>"
            f"<td>{k.etiket or '-'}</td>"
            f"<td><b>{k.ip}</b></td>"
            f"<td>{k.port}</td>"
            f"<td>{k.servis}</td>"
            f"<td>{k.versiyon}</td>"
            f"<td><span class='{rc}'>{k.risk}</span></td>"
            f"<td class='{dc}'>{k.durum}</td>"
            f"<td>{k.notlar or '-'}</td>"
            f"</tr>"
        )
    h += f"</table><footer>TorunNet SOC &mdash; {zaman}</footer></body></html>"
    return Response(
        h,
        mimetype="text/html; charset=utf-8",
        headers={
            "Content-Disposition":
                f"attachment;filename=TorunNet_{datetime.now().strftime('%Y%m%d')}.html"
        },
    )


# ── Aksiyon Kaydet ────────────────────────────────────────────────────────────

@reports_bp.route("/aksiyon_kaydet", methods=["POST"])
@giris_gerekli
def aksiyon_kaydet():
    hedef_ip   = request.form.get("hedef_ip",    "").strip()
    hedef_port = request.form.get("hedef_port",  "").strip()
    risk       = request.form.get("risk_seviyesi","").strip()
    durum      = request.form.get("islem_durumu", "Açık").strip()
    etiket     = request.form.get("hedef_etiket", "").strip()
    notlar     = request.form.get("islem_notu",   "").strip()

    try:
        zaman       = datetime.now().strftime("%Y-%m-%d %H:%M")
        muhurlu_not = f"[{zaman}] {notlar}" if notlar else f"[{zaman}] Kayıt güncellendi."
        kayitlar    = db_session.query(Gecmis).filter_by(ip=hedef_ip, port=hedef_port).all()
        for k in kayitlar:
            k.durum  = durum
            k.notlar = muhurlu_not
            if risk:   k.risk   = risk
            if etiket: k.etiket = etiket
        db_session.commit()
    except Exception as exc:
        db_session.rollback()
        logger.error(f"aksiyon_kaydet hatası: {exc}", exc_info=True)
    
    sekme = "TabCanliSonuc"
    if request.referrer and "sekme=" in request.referrer:
        import re
        match = re.search(r"sekme=([^&]+)", request.referrer)
        if match:
            sekme = match.group(1)

    return redirect(url_for("dash.ana_sayfa", sekme=sekme, mesaj="Aksiyon kaydedildi."))


# ── CVE Detay API ─────────────────────────────────────────────────────────────

@reports_bp.route("/cve_detay")
@giris_gerekli
def cve_detay():
    cve_id = request.args.get("cve", "").strip().upper()
    if not re.match(r"^CVE-\d{4}-\d{4,}$", cve_id):
        return jsonify({"hata": "Geçersiz CVE formatı."})

    hdrs = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

    # 1) NVD API
    try:
        r = requests.get(
            f"https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={cve_id}",
            timeout=6, headers=hdrs,
        )
        if r.status_code == 200:
            items = r.json().get("vulnerabilities", [])
            if items:
                cve_obj = items[0].get("cve", {})
                descs   = cve_obj.get("descriptions", [])
                acik    = next(
                    (x["value"] for x in descs if x.get("lang") == "en"),
                    "Açıklama bulunamadı.",
                )
                metrics = cve_obj.get("metrics", {})
                skor = siddet = vektor = "N/A"
                for key in ("cvssMetricV31", "cvssMetricV30", "cvssMetricV2"):
                    ml = metrics.get(key, [])
                    if ml:
                        cd     = ml[0].get("cvssData", {})
                        skor   = cd.get("baseScore", "N/A")
                        siddet = cd.get("baseSeverity", ml[0].get("baseSeverity", "N/A"))
                        vektor = cd.get("vectorString", "N/A")
                        break
                return jsonify({"skor": str(skor), "siddet": siddet, "vektor": vektor, "aciklama": acik})
    except Exception:
        pass

    # 2) circl.lu
    try:
        r2 = requests.get(f"https://cve.circl.lu/api/cve/{cve_id}", timeout=5, headers=hdrs)
        if r2.status_code == 200 and r2.text.strip() not in ("", "null"):
            d = r2.json()
            if d:
                skor   = d.get("cvss3") or d.get("cvss") or "N/A"
                vektor = d.get("cvss3-vector") or d.get("access", {}).get("vector", "N/A") or "N/A"
                return jsonify({
                    "skor": str(skor), "siddet": _skor_siddet(skor),
                    "vektor": vektor, "aciklama": d.get("summary", "Açıklama bulunamadı."),
                })
    except Exception:
        pass

    # 3) MITRE
    try:
        r3 = requests.get(f"https://cveawg.mitre.org/api/cve/{cve_id}", timeout=5, headers=hdrs)
        if r3.status_code == 200:
            dl  = r3.json().get("containers", {}).get("cna", {}).get("descriptions", [])
            acik = dl[0].get("value", "Açıklama bulunamadı.") if dl else "Açıklama bulunamadı."
            return jsonify({"skor": "N/A", "siddet": "Tasnif Edilmedi", "vektor": "N/A", "aciklama": acik})
    except Exception:
        pass

    return jsonify({
        "skor": "N/A", "siddet": "Bilinmiyor", "vektor": "N/A",
        "aciklama": f"{cve_id} detayları şu an çekilemiyor.",
    })


def _skor_siddet(skor) -> str:
    try:
        s = float(skor)
        if s >= 9.0: return "CRITICAL"
        if s >= 7.0: return "HIGH"
        if s >= 4.0: return "MEDIUM"
        return "LOW"
    except (ValueError, TypeError):
        return "N/A"