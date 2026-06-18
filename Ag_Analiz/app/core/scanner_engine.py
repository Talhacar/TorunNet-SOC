import os
import re
import sys
import queue
import shlex
import threading
import subprocess
import time
import uuid  # v5.1 Oturum izolasyonu için eklendi
from datetime import datetime
from typing import Optional, Dict, List, Any

from logging_setup import get_logger

logger = get_logger("scanner")


# ═══════════════════════════════════════════════════════════════════════════════
# §1  RİSK MATRİSİ
# ═══════════════════════════════════════════════════════════════════════════════

KRITIK_PORTLAR: frozenset = frozenset({
    "21", "22", "23", "25", "53", "69", "80", "110", "111",
    "135", "139", "143", "161", "162", "389", "443", "445",
    "512", "513", "514", "593", "636", "873", "1433", "1434",
    "1521", "2049", "3306", "3389", "4444", "5432", "5900",
    "5985", "5986", "6379", "6667", "8080", "8443", "9200", "27017",
})

TEHLIKELI_KALIPLAR: tuple = (
    "ms17-010", "wannacry", "eternalblue", "log4shell", "log4j",
    "cve-2021-44228", "shellshock", "heartbleed", "bluekeep",
    "printnightmare", "zerologon", "proxylogon", "dirty cow",
    "polkit", "pwnkit", "vulnerable", "exploitable",
)

KRITIK_SERVISLER: frozenset = frozenset({
    "telnet", "ftp", "rdp", "vnc", "smb", "netbios", "mssql", "mysql",
    "postgres", "oracle", "redis", "mongodb", "elasticsearch", "rpc",
    "snmp", "nfs", "rsh", "rlogin", "rexec", "tftp",
})


def _risk_siniflandir(port: str, servis: str, versiyon: str, zafiyet_metni: str = "") -> str:
    p = port.strip()
    s = servis.lower()
    v = versiyon.lower()
    z = zafiyet_metni.lower()

    if re.search(r"cve-\d{4}-\d+", v, re.IGNORECASE) or re.search(r"cve-\d{4}-\d+", z, re.IGNORECASE):
        return "🚨 TEHLİKE (CVE)"

    if any(k in v for k in TEHLIKELI_KALIPLAR) or any(k in z for k in TEHLIKELI_KALIPLAR):
        return "🚨 TEHLİKE"

    if p in KRITIK_PORTLAR or any(ks in s for ks in KRITIK_SERVISLER):
        return "⚠️ KRİTİK"

    return "Güvenli"


# ═══════════════════════════════════════════════════════════════════════════════
# §2  GLOBAL DURUM
# ═══════════════════════════════════════════════════════════════════════════════

_durum_lock = threading.RLock()

tarama_durumu: Dict[str, Any] = {
    "yuzde":           0,
    "asama":           "Hazır",
    "aktif":           False,
    "iptal_edildi":    False,
    "log":             "",
    "sonuclar":        [],
    "kuyruk_sayisi":   0,
    "scan_session_id": "",
}

_nmap_proc:      Optional[subprocess.Popen] = None
_ram_kuyrugu:    queue.Queue                = queue.Queue()
_iptal_istendi:  threading.Event            = threading.Event()

_worker_lock:    threading.Lock             = threading.Lock()
_worker_thread:  Optional[threading.Thread] = None


# ═══════════════════════════════════════════════════════════════════════════════
# §3  DURUM YARDIMCILARI
# ═══════════════════════════════════════════════════════════════════════════════

def _durum_guncelle(**kwargs) -> None:
    with _durum_lock:
        tarama_durumu.update(kwargs)


def _log_ekle(metin: str) -> None:
    with _durum_lock:
        tarama_durumu["log"] += metin
        if len(tarama_durumu["log"]) > 15_000:
            tarama_durumu["log"] = "... [Log kısaltıldı] ...\n" + tarama_durumu["log"][-10_000:]


def _durum_tamamla(sonuclar: list, asama: str = "İşlem Tamamlandı") -> None:
    with _durum_lock:
        tarama_durumu.update({
            "sonuclar":      sonuclar,
            "yuzde":         100,
            "asama":         asama,
            "aktif":         False,
            "iptal_edildi":  False,
            "kuyruk_sayisi": _ram_kuyrugu.qsize(),
        })


def _durum_iptal(asama: str = "Durduruldu") -> None:
    with _durum_lock:
        tarama_durumu.update({
            "yuzde":         0,
            "asama":         asama,
            "aktif":         False,
            "iptal_edildi":  True,
            "kuyruk_sayisi": _ram_kuyrugu.qsize(),
        })


def _durum_hata(asama: str = "Hata") -> None:
    with _durum_lock:
        tarama_durumu.update({
            "yuzde":         0,
            "asama":         asama,
            "aktif":         False,
            "iptal_edildi":  False,
            "kuyruk_sayisi": _ram_kuyrugu.qsize(),
        })


def durum_snapshot() -> dict:
    with _durum_lock:
        return dict(tarama_durumu)


_KALKAN_VARSAYILAN = {
    "--host-timeout":        "15m",
    "--max-retries":         "2",
    "--max-rtt-timeout":     "500ms",
    "--initial-rtt-timeout": "300ms",
    # DÜZELTME: None → "300" — min-rate aktif edildi, tarama hızı belirgin artacak
    "--min-rate":            "300",
}


def _zaman_asimi_kalkani(komut_args: str) -> str:
    eklenecekler: List[str] = []
    for parametre, deger in _KALKAN_VARSAYILAN.items():
        if deger is None: continue
        if parametre not in komut_args:
            eklenecekler.append(f"{parametre} {deger}")

    if eklenecekler:
        eklenti = " ".join(eklenecekler)
        _log_ekle(f"\n>> [🛡️ KALKAN] Zaman aşımı korumaları eklendi: {eklenti}\n")
        return f"{komut_args} {eklenti}"
    return komut_args


# ═══════════════════════════════════════════════════════════════════════════════
# §4  DB YARDIMCILARI VE OTURUM BULUCULAR
# ═══════════════════════════════════════════════════════════════════════════════

def _get_dbs():
    from app.extensions import db_session
    return db_session


def _db_gorev_kaydet(hedef_ip: str, komut: str, etiket: str, kullanici_id: int = 1) -> int:
    try:
        from app.models import GorevKuyrugu
        dbs = _get_dbs()
        gorev = GorevKuyrugu(hedef_ip=hedef_ip, komut=komut, etiket=etiket, durum="bekliyor", kullanici_id=kullanici_id)
        dbs.add(gorev)
        dbs.commit()
        return gorev.id
    except Exception as exc:
        logger.error(f"_db_gorev_kaydet: {exc}", exc_info=True)
        try: _get_dbs().rollback()
        except Exception: pass
        return -1


def _db_gorev_guncelle(gorev_id: int, durum: str) -> None:
    if gorev_id < 0: return
    try:
        from app.models import GorevKuyrugu
        dbs = _get_dbs()
        g = dbs.get(GorevKuyrugu, gorev_id)
        if g:
            g.durum = durum
            if durum == "calisıyor":
                g.baslama_t = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            elif durum in ("bitti", "hata", "iptal"):
                g.bitis_t = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            dbs.commit()
    except Exception as exc:
        logger.error(f"_db_gorev_guncelle: {exc}", exc_info=True)


def _db_bekleyen_gorevleri_yukle():
    try:
        from app.models import GorevKuyrugu
        dbs = _get_dbs()
        gorevler = dbs.query(GorevKuyrugu).filter_by(durum="bekliyor").all()
        for g in gorevler:
            _ram_kuyrugu.put({
                "id":           g.id,
                "ip":           g.hedef_ip,
                "komut":        g.komut,
                "etiket":       g.etiket,
                "kullanici_id": getattr(g, "kullanici_id", 1),
            })
    except Exception as exc:
        logger.warning(f"_db_bekleyen_gorevleri_yukle: {exc}")


def get_son_tarama_sonuclari(kullanici_id: Optional[int] = None, session_id: str = "") -> list:
    if not session_id:
        session_id = _son_session_id_bul(kullanici_id)
    if not session_id:
        return []
    try:
        from app.models import Gecmis
        dbs = _get_dbs()
        sorgu = dbs.query(Gecmis).filter(Gecmis.scan_session_id == session_id)
        if kullanici_id:
            sorgu = sorgu.filter(Gecmis.kullanici_id == kullanici_id)

        kayitlar = sorgu.order_by(Gecmis.ip, Gecmis.id).all()
        if not kayitlar: return []

        ip_sozluk: Dict[str, dict] = {}
        for k in kayitlar:
            ip = k.ip
            if ip not in ip_sozluk:
                ip_sozluk[ip] = {
                    "ip":       ip,
                    "mac":      k.mac    or "Bilinmiyor",
                    "os":       k.os     or "Bilinmiyor",
                    "etiket":   k.etiket or "",
                    "aktif":    True,
                    "bulgular": [],
                }
            ip_sozluk[ip]["bulgular"].append({
                "port":     k.port     or "---",
                "proto":    k.proto    or "---",
                "servis":   k.servis   or "",
                "versiyon": k.versiyon or "",
                "risk":     k.risk     or "Güvenli",
                "durum":    k.durum    or "Açık",
                "notlar":   k.notlar   or "",
            })
        return list(ip_sozluk.values())
    except Exception as exc:
        logger.error(f"get_son_tarama_sonuclari: {exc}", exc_info=True)
        return []


def _son_session_id_bul(kullanici_id: Optional[int] = None) -> str:
    try:
        from app.models import Gecmis
        from sqlalchemy import text as _text
        dbs = _get_dbs()
        if kullanici_id:
            sonuc = dbs.execute(_text("SELECT scan_session_id FROM gecmis WHERE kullanici_id = :uid AND scan_session_id != '' AND scan_session_id IS NOT NULL ORDER BY id DESC LIMIT 1"), {"uid": kullanici_id}).fetchone()
        else:
            sonuc = dbs.execute(_text("SELECT scan_session_id FROM gecmis WHERE scan_session_id != '' AND scan_session_id IS NOT NULL ORDER BY id DESC LIMIT 1")).fetchone()
        return (sonuc[0] or "") if sonuc else ""
    except Exception as exc:
        logger.debug(f"_son_session_id_bul: {exc}")
        return ""


# ═══════════════════════════════════════════════════════════════════════════════
# §5  PARSER & ADAPTOR (Bilinmiyor Filtresi Eklenmiş Hali)
# ═══════════════════════════════════════════════════════════════════════════════

_KAPALI_KALIPLARI: tuple = ("host seems down", "0 hosts up", "filtered", "no ports found", "host is down")
_KAPALI_PORT     = "N/A"
_KAPALI_SERVIS   = "Cihaz Kapalı / Firewalled"
_KAPALI_VERSIYON = "Nmap: Hedefe ulaşılamadı. Cihaz kapalı veya Firewall paketleri DROP ediyor."


def _kapatili_cihaz_kaydet(hedef_ip: str, hedef_etiket: str = "", tarama_tipi: str = "Bilinmiyor", kullanici_id: int = 1, scan_session_id: str = "") -> list:
    # ── DÜZELTME: "Bilinmiyor" diye gelen geçersiz verileri tamamen engelle ──
    if not hedef_ip or hedef_ip == "Bilinmiyor":
        logger.info("Geçersiz hayalet IP bloklandı, envanter kirletilmedi.")
        return []

    tarih = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        from app.models import Gecmis, Envanter
        dbs = _get_dbs()
        dbs.query(Gecmis).filter_by(ip=hedef_ip).delete(synchronize_session=False)

        kayit = Gecmis(
            tarih=tarih, ip=hedef_ip, mac="Bilinmiyor", os="Bilinmiyor",
            port=_KAPALI_PORT, proto="---", servis=_KAPALI_SERVIS, versiyon=_KAPALI_VERSIYON,
            risk="ℹ️ BİLGİ", durum="Kapalı / Firewalled", etiket=hedef_etiket,
            tarama_tipi=tarama_tipi, kullanici_id=kullanici_id, scan_session_id=scan_session_id
        )
        dbs.add(kayit)

        envanter = dbs.query(Envanter).filter_by(ip=hedef_ip).first()
        if envanter:
            envanter.tarih  = tarih
            envanter.etiket = hedef_etiket or envanter.etiket
        else:
            dbs.add(Envanter(ip=hedef_ip, mac="Bilinmiyor", os="Bilinmiyor", tarih=tarih, etiket=hedef_etiket))

        dbs.commit()
    except Exception as exc:
        logger.error(f"_kapatili_cihaz_kaydet DB: {exc}", exc_info=True)
        try: _get_dbs().rollback()
        except Exception: pass

    return [{
        "ip": hedef_ip, "mac": "Bilinmiyor", "os": "Bilinmiyor", "etiket": hedef_etiket, "aktif": False,
        "bulgular": [{"port": _KAPALI_PORT, "proto": "---", "servis": _KAPALI_SERVIS, "versiyon": _KAPALI_VERSIYON, "risk": "ℹ️ BİLGİ", "durum": "Kapalı / Firewalled", "notlar": ""}]
    }]


def _satir_zafiyet_mi(satir: str) -> bool:
    s_lower = satir.lower().strip()
    if not s_lower or any(d in s_lower for d in ("subject:", "issuer:", "public key", "http-title", "ciphers:")): return False
    return any(k in s_lower for k in ("vulnerable", "vuln", "cve-", "exploit", "ms17-010", "eternalblue", "log4j"))


def _metni_ayikla_ve_kaydet(nmap_ciktisi: str, hedef_etiket: str = "", tarama_tipi: str = "Bilinmiyor", kullanici_id: int = 1, scan_session_id: str = "") -> list:
    gruplu:   list = []
    cihazlar: dict = {}
    guncel_ip:      Optional[str]  = None
    aktif_port_ref: Optional[dict] = None   
    sm_durum:       str            = "bosta"

    for satir in nmap_ciktisi.split("\n"):
        s = satir.strip()
        if not s: continue

        if "Tarama Hedefi:" in s:
            ip_ham    = s.split("Hedefi:")[-1].strip()
            guncel_ip = ip_ham.split("(")[1].replace(")", "").strip() if "(" in ip_ham else ip_ham
            
            # ── DÜZELTME: "Bilinmiyor" veya boş IP tespiti koruması ──
            if guncel_ip and guncel_ip != "Bilinmiyor":
                cihazlar.setdefault(guncel_ip, {"mac": "Bilinmiyor", "os": "Bilinmiyor", "portlar": [], "host_zafiyetler": [], "aktif": False})
            sm_durum = "bosta"; aktif_port_ref = None
            continue

        if not guncel_ip or guncel_ip == "Bilinmiyor": continue

        if "Sistem Aktif" in s: cihazlar[guncel_ip]["aktif"] = True; continue
        
        mac_m = re.search(r"MAC Address:\s*([0-9A-F:]+)", s, re.IGNORECASE)
        if mac_m: cihazlar[guncel_ip]["mac"] = mac_m.group(1); continue

        os_m = re.search(r"(?:OS details:|Running:|OS guess:)\s+([^,;\n]+)", s)
        if os_m: cihazlar[guncel_ip]["os"] = os_m.group(1).strip(); continue

        port_m = re.match(r"^(\d+)/([a-zA-Z]+)\s+open\s+(.*)", s)
        if port_m:
            gp, pr, rem = port_m.group(1), port_m.group(2).upper(), port_m.group(3).split()
            srv = rem[0].upper() if rem else "BİLİNMİYOR"
            ver = " ".join(rem[1:]) if len(rem) > 1 else ""
            
            yeni_port = {"port": gp, "proto": pr, "servis": srv, "versiyon": ver, "risk": _risk_siniflandir(gp, srv, ver, ""), "zafiyet_satirlari": []}
            cihazlar[guncel_ip]["portlar"].append(yeni_port)
            aktif_port_ref = yeni_port; sm_durum = "port"
            continue

        if s.startswith("|") and sm_durum == "port" and aktif_port_ref:
            temiz = re.sub(r"^\|[_\s]*", "", s).strip()
            if temiz and _satir_zafiyet_mi(temiz): aktif_port_ref["zafiyet_satirlari"].append(temiz)

    tarih = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        from app.models import Gecmis, Envanter
        from app.extensions import get_write_lock
        dbs, lock = _get_dbs(), get_write_lock()

        with lock:
            for ip, veri in cihazlar.items():
                if not ip or ip == "Bilinmiyor": continue # ── EN BÜYÜK KORUMA KALKANI ──

                envanter = dbs.query(Envanter).filter_by(ip=ip).first()
                if envanter:
                    envanter.mac, envanter.os, envanter.tarih, envanter.etiket = veri["mac"], veri["os"], tarih, hedef_etiket
                else:
                    dbs.add(Envanter(ip=ip, mac=veri["mac"], os=veri["os"], tarih=tarih, etiket=hedef_etiket))

                dbs.query(Gecmis).filter_by(ip=ip).delete(synchronize_session=False)
                
                if not veri["portlar"]:
                    dbs.add(Gecmis(tarih=tarih, ip=ip, mac=veri["mac"], os=veri["os"], port="-", proto="---", servis="Filtrelendi", versiyon="Açık port bulunamadı.", risk="ℹ️ BİLGİ", durum="Filtrelendi/Açık Port Yok", etiket=hedef_etiket, tarama_tipi=tarama_tipi, kullanici_id=kullanici_id, scan_session_id=scan_session_id))
                    continue

                for p in veri["portlar"]:
                    notlar = "; ".join(p["zafiyet_satirlari"])
                    dbs.add(Gecmis(tarih=tarih, ip=ip, mac=veri["mac"], os=veri["os"], port=p["port"], proto=p["proto"], servis=p["servis"], versiyon=p["versiyon"], risk=p["risk"], durum="Çözüldü" if "GÜVENL" in p["risk"].upper() else "Açık", notlar=notlar, etiket=hedef_etiket, tarama_tipi=tarama_tipi, kullanici_id=kullanici_id, scan_session_id=scan_session_id))
            dbs.commit()
    except Exception as exc:
        logger.error(f"_metni_ayikla_ve_kaydet DB Hatası: {exc}", exc_info=True)
        try: _get_dbs().rollback()
        except Exception: pass

    # Ön yüze map'leme işlemi
    for ip, veri in cihazlar.items():
        if not ip or ip == "Bilinmiyor": continue
        bulgular = []
        for p in veri["portlar"]:
            bulgular.append({"port": p["port"], "proto": p["proto"], "servis": p["servis"], "versiyon": p["versiyon"], "risk": p["risk"], "durum": "Açık", "notlar": "; ".join(p["zafiyet_satirlari"])})
        if not bulgular:
            bulgular.append({"port": "-", "proto": "---", "servis": "Filtrelendi", "versiyon": "Açık port bulunamadı.", "risk": "ℹ️ BİLGİ", "durum": "Filtrelendi/Açık Port Yok", "notlar": ""})
        
        gruplu.append({"ip": ip, "mac": veri["mac"], "os": veri["os"], "etiket": hedef_etiket, "aktif": veri["aktif"], "bulgular": bulgular})

    if not gruplu and cihazlar:
        hedef_ip = next(iter(cihazlar))
        if hedef_ip and hedef_ip != "Bilinmiyor":
            gruplu = _kapatili_cihaz_kaydet(hedef_ip, hedef_etiket, tarama_tipi, kullanici_id, scan_session_id)

    return gruplu


# ═══════════════════════════════════════════════════════════════════════════════
# §6  SCANNER MOTORU SÜREÇ YÖNETİCİSİ
# ═══════════════════════════════════════════════════════════════════════════════

class ScannerMotoru:

    @classmethod
    def baslat(cls) -> None:
        global _worker_thread
        with _worker_lock:
            if _worker_thread is None or not _worker_thread.is_alive():
                _worker_thread = threading.Thread(target=cls._kuyruk_dinleyici, daemon=True, name="ScanWorker")
                _worker_thread.start()

    @staticmethod
    def kuyruga_ekle(hedef_ip: str, komut_argumanlari: str, cihaz_etiketi:     str = "", kullanici_id:      int = 1) -> int:
        with _durum_lock: motor_aktif = tarama_durumu["aktif"]
        if not motor_aktif: _iptal_istendi.clear()

        komut_argumanlari = _zaman_asimi_kalkani(komut_argumanlari)
        ScannerMotoru.baslat()

        gorev_id = _db_gorev_kaydet(hedef_ip, komut_argumanlari, cihaz_etiketi, kullanici_id)
        _ram_kuyrugu.put({"id": gorev_id, "ip": hedef_ip, "komut": komut_argumanlari, "etiket": cihaz_etiketi, "kullanici_id": kullanici_id})

        with _durum_lock:
            qs = _ram_kuyrugu.qsize()
            tarama_durumu.update({"kuyruk_sayisi": qs, "iptal_edildi": False})
            if not tarama_durumu["aktif"]:
                tarama_durumu.update({"aktif": True, "yuzde": 0, "asama": "Görev Sıraya Alındı..."})
            else:
                tarama_durumu["log"] += f"\n>> [{hedef_ip}] sıraya eklendi. ({qs} görev)\n"
        return _ram_kuyrugu.qsize()

    @staticmethod
    def durdur() -> bool:
        global _nmap_proc
        _iptal_istendi.set()
        with _ram_kuyrugu.mutex: _ram_kuyrugu.queue.clear()
        with _durum_lock: proc = _nmap_proc

        if proc is not None:
            try:
                if sys.platform == "win32": subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)], creationflags=0x08000000, timeout=5)
                else: os.killpg(os.getpgid(proc.pid), 9)
            except Exception: pass

        _durum_iptal("Sistem Hazır (Durduruldu)")
        return True

    @classmethod
    def _kuyruk_dinleyici(cls) -> None:
        while True:
            gorev = None
            try:
                try: gorev = _ram_kuyrugu.get(timeout=5)
                except queue.Empty: continue
                _durum_guncelle(kuyruk_sayisi=_ram_kuyrugu.qsize())
                cls._calistir(gorev)
            except Exception as exc:
                logger.error(f"Worker Hatası: {exc}")
            finally:
                if gorev: _ram_kuyrugu.task_done()

    @staticmethod
    def _calistir(gorev: dict) -> None:
        global _nmap_proc
        gorev_id, hedef_ip, komut_args, etiket, kullanici_id = gorev.get("id", -1), gorev["ip"], gorev["komut"], gorev["etiket"], gorev.get("kullanici_id", 1)

        _iptal_istendi.clear()
        _db_gorev_guncelle(gorev_id, "calisıyor")
        aktif_session_id = str(uuid.uuid4())

        with _durum_lock:
            tarama_durumu.update({
                "aktif": True, "yuzde": 0, "asama": "Motor Başlatılıyor...", "iptal_edildi": False, "sonuclar": [], "scan_session_id": aktif_session_id,
                "log": f">>> Tarama Başlatılıyor...\nHedef IP: {hedef_ip}\nOturum ID: {aktif_session_id}\n"
            })

        env, nmap_exe, cwd = os.environ.copy(), "nmap", None
        yerel = os.path.join(os.getcwd(), "nmap", "nmap.exe")
        if os.path.exists(yerel):
            cwd, nmap_exe = os.path.dirname(yerel), yerel
            env["PATH"] = cwd + os.pathsep + env.get("PATH", "")

        komut = [nmap_exe, "--stats-every", "2s"]
        try:
            komut.extend(shlex.split(komut_args, posix=(sys.platform != "win32")))
            komut.append(hedef_ip.strip())
        except Exception:
            _durum_hata("Komut Parametre Hatası")
            return

        # DÜZELTME 3: nmap stats satırlarından % çekmek için regex
        _RE_PROGRESS = re.compile(r"About\s+([\d.]+)%\s+done", re.IGNORECASE)
        _RE_STATS    = re.compile(r"^Stats:", re.IGNORECASE)

        try:
            cf = 0x08000000 if sys.platform == "win32" else 0
            proc = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, bufsize=1, encoding=("cp1254" if sys.platform == "win32" else "utf-8"), errors="replace", creationflags=cf, env=env, cwd=cwd)
            with _durum_lock: _nmap_proc = proc

            tam_cikti = []
            for line in iter(proc.stdout.readline, ""):
                if _iptal_istendi.is_set(): break
                s = line.strip()
                if not s: continue

                # ── DÜZELTME 1: nmap --stats-every 2s çıktısından % yakala ──
                # Örnek satır: "SYN Stealth Scan Timing: About 23.45% done; ETC: ..."
                # Bu satırlar parser'a girmemeli; sadece yüzde güncellenir.
                pct_m = _RE_PROGRESS.search(s)
                if pct_m:
                    try:
                        pct = float(pct_m.group(1))
                        # 0-94 arasında tut (95 DB güncelleme aşamasına ayrılmış)
                        pct = min(94.0, max(0.0, pct))
                        _durum_guncelle(yuzde=pct, asama=f"Taranıyor... %{pct:.0f}")
                    except ValueError:
                        pass
                    _log_ekle(s + "\n")   # log'a yaz ama tam_cikti'ye EKLEME
                    continue
                if _RE_STATS.match(s):
                    _log_ekle(s + "\n")   # "Stats: 0:01:34 elapsed..." satırı — parser'a girmesin
                    continue

                s = s.replace("Starting Nmap", "Nmap Başlatılıyor").replace("Nmap scan report for", "Tarama Hedefi:").replace("Host is up", "🟢 Sistem Aktif")
                tam_cikti.append(s)
                _log_ekle(s + "\n")

            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                logger.warning("proc.wait() zaman aşımı (30s) — process zorla sonlandırılıyor.")
                try:
                    if sys.platform == "win32":
                        subprocess.call(["taskkill", "/F", "/T", "/PID", str(proc.pid)], creationflags=0x08000000, timeout=5)
                    else:
                        os.killpg(os.getpgid(proc.pid), 9)
                except Exception:
                    pass
                proc.wait()
            if _iptal_istendi.is_set():
                _db_gorev_guncelle(gorev_id, "iptal")
                return   

            full_out = "\n".join(tam_cikti)

            if proc.returncode == 0:
                _durum_guncelle(yuzde=95, asama="Veritabanı Güncelleniyor...")
                sonuclar = _metni_ayikla_ve_kaydet(full_out, etiket, "Özel Tarama", kullanici_id, scan_session_id=aktif_session_id)
                _durum_tamamla(sonuclar=sonuclar, asama="İşlem Tamamlandı")
                _db_gorev_guncelle(gorev_id, "bitti")
            else:
                _durum_hata("Nmap Hatası Gözlendi")
                _db_gorev_guncelle(gorev_id, "hata")
        except Exception as exc:
            logger.error(f"Kritik tarama hatası: {exc}")
            _durum_hata("Sistem Çalışma Hatası")