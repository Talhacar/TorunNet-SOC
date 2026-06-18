"use strict";

// ── CSRF Token ────────────────────────────────────────────────────────────────

function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.getAttribute("content")) {
        return meta.getAttribute("content");
    }
    const input = document.querySelector('input[name="csrf_token"]');
    return input ? input.value : "";
}

// ── Nmap Komut Kutusu ─────────────────────────────────────────────────────────

function nmapKutusunaIsle(yeniProfil) {
    if (yeniProfil) window._aktifNmapProfili = yeniProfil;
    if (!window._aktifNmapProfili) window._aktifNmapProfili = "-sT -sV -T4 -n -Pn --open";
    const ipKutusu     = document.getElementById("gercek_hedef_ip");
    const etiketKutusu = document.querySelector('[name="cihaz_etiketi"]');
    const ozelKomut    = document.getElementById("ozel_komut_input");
    const yazilanIp    = ipKutusu ? ipKutusu.value.trim() : "";
    if (yazilanIp.includes("/") && etiketKutusu && etiketKutusu.value === "") {
        etiketKutusu.value = yazilanIp + " Taraması";
    }
    if (ozelKomut) ozelKomut.value = window._aktifNmapProfili;
}

// ── Hızlı Tara ────────────────────────────────────────────────────────────────

function hizliTara(ip) {
    const hedefInput   = document.getElementById("gercek_hedef_ip");
    const profilSelect = document.getElementById("profil_input");
    if (!hedefInput || !profilSelect) return;
    hedefInput.value  = ip;
    profilSelect.value = "-sT -sV -T4 -n -Pn --open";
    nmapKutusunaIsle("-sT -sV -T4 -n -Pn --open");
    if (typeof window.sekmeAc === "function") window.sekmeAc(null, "TabTarama");
    setTimeout(() => {
        const btnTara = document.getElementById("btnTara");
        if (btnTara && !btnTara.disabled) taramaBaslatJS(null);
    }, 400);
}

// ── Otomatik Tarama ───────────────────────────────────────────────────────────

function otoTaramaGorselGuncelle(checkbox) {
    const saatKapsayici = document.getElementById("oto_saat_kapsayici");
    const anaButon      = document.getElementById("btnTara");
    if (saatKapsayici) saatKapsayici.style.display = checkbox.checked ? "flex" : "none";
    if (anaButon) {
        anaButon.innerHTML = checkbox.checked ? "🌙 GÖREVİ ZAMANLA" : "🚀 TARAMAYI BAŞLAT";
        anaButon.className = checkbox.checked ? "btn btn-mor"        : "btn btn-mavi";
    }
}

// ── Tarama Başlat / Durdur ────────────────────────────────────────────────────

function taramaBaslatJS(event) {
    if (event) { event.preventDefault(); event.stopPropagation(); }
    const form = document.getElementById("taramaFormu");
    if (!form) return;
    if (!form.checkValidity()) { form.reportValidity(); return; }

    const csrfToken = getCsrfToken();
    const btnTara   = document.getElementById("btnTara");
    const otoCheck  = document.getElementById("oto_tarama_check");

    if (otoCheck && otoCheck.checked) {
        const otoIpEl    = form.querySelector('[name="hedef_ip"]');
        const otoKomutEl = form.querySelector('[name="ozel_komut"]');
        const saatEl     = document.getElementById("otomatik_saat");
        const tekrarEl   = document.getElementById("otomatik_tekrar");
        if (!otoIpEl || !otoIpEl.value.trim()) { alert("Otomatik tarama için hedef IP zorunludur."); return; }
        const params = new URLSearchParams();
        params.append("oto_ip",     otoIpEl.value.trim());
        params.append("oto_profil", otoKomutEl ? otoKomutEl.value.trim() : "");
        params.append("oto_saat",   saatEl  ? saatEl.value  : "03:00");
        params.append("oto_tekrar", tekrarEl ? tekrarEl.value : "tek");
        params.append("csrf_token", csrfToken);
        if (btnTara) { btnTara.innerText = "⏳ AYARLANIYOR..."; btnTara.disabled = true; }
        fetch("/oto_kaydet", { method: "POST", headers: { "X-CSRFToken": csrfToken }, body: params })
            .then(res => { if (!res.ok) throw new Error("Hata"); return res.json(); })
            .then(() => { window.location.href = "/?sekme=TabTarama"; })
            .catch(() => {
                alert("Ayar kaydedilemedi!");
                if (btnTara) { btnTara.innerText = "🌙 GÖREVİ ZAMANLA"; btnTara.disabled = false; }
            });
        return;
    }

    sessionStorage.setItem("tarama_bekleniyor", "true");
    if (typeof window.sekmeAc === "function") window.sekmeAc(null, "TabTarama");

    const hedefIpEl = document.getElementById("gercek_hedef_ip");
    const profilEl  = document.getElementById("profil_input");
    const lblHedef  = document.getElementById("lbl_aktif_hedef");
    const lblProfil = document.getElementById("lbl_aktif_profil");
    if (lblHedef && hedefIpEl) lblHedef.innerText = hedefIpEl.value.trim() || "-";
    if (lblProfil && profilEl && profilEl.options[profilEl.selectedIndex])
        lblProfil.innerText = profilEl.options[profilEl.selectedIndex].text || "-";

    if (btnTara) { btnTara.disabled = true; btnTara.innerText = "⏳ Başlatılıyor..."; }
    const fd = new FormData(form);
    if (!fd.get("csrf_token")) fd.set("csrf_token", csrfToken);
    fetch("/tara", { method: "POST", headers: { "X-CSRFToken": csrfToken }, body: fd })
        .then(res => { if (!res.ok) throw new Error("Hata"); return res.json(); })
        .then(data => {
            if (data.hata) {
                sessionStorage.removeItem("tarama_bekleniyor");
                alert("Tarama başlatılamadı:\n" + data.hata);
                if (window.sseClient) window.sseClient.pasifStateYukle();
                if (btnTara) { btnTara.disabled = false; btnTara.innerText = "🚀 TARAMAYI BAŞLAT"; }
            } else {
                if (window.sseClient) window.sseClient.aktifStateYukle();
            }
        })
        .catch(() => {
            sessionStorage.removeItem("tarama_bekleniyor");
            alert("Sunucuya bağlanılamadı.");
            if (window.sseClient) window.sseClient.pasifStateYukle();
            if (btnTara) { btnTara.disabled = false; btnTara.innerText = "🚀 TARAMAYI BAŞLAT"; }
        });
}

function taramaDurdurJS() {
    sessionStorage.removeItem("tarama_bekleniyor");
    const asamaMetni = document.getElementById("asama-metni");
    const progFill   = document.getElementById("progress-fill");
    if (asamaMetni) asamaMetni.innerText = "🛑 Tarama iptal ediliyor...";
    if (progFill)   progFill.style.background = "#EF4444";
    fetch("/tarama_durdur", { method: "POST", headers: { "X-CSRFToken": getCsrfToken() } })
        .then(res => res.json())
        .then(() => { if (window.sseClient) window.sseClient.pasifStateYukle(); });
}

// ── Diğer Mevcut Fonksiyonlar ─────────────────────────────────────────────────

function havuzdanSilJS(hedefIp) {
    if (!hedefIp) return;
    if (!confirm(`"${hedefIp}" adresini IP Havuzundan silmek istediğinize emin misiniz?`)) return;
    fetch("/havuzdan_sil", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": getCsrfToken() },
        body: JSON.stringify({ ip: hedefIp }),
    })
    .then(res => res.json())
    .then(data => {
        if (data.basari) window.location.href = "/?sekme=TabIpHavuzu&mesaj=IP+Basariyla+Silindi";
        else alert("Silme başarısız: " + data.hata);
    });
}

function adminSifreModalAc(id, kadi) {
    const idEl    = document.getElementById("admin_sifre_hedef_id");
    const kadiEl  = document.getElementById("admin_sifre_hedef_kadi");
    const isimEl  = document.getElementById("hedef_personel_isim");
    const modalEl = document.getElementById("adminSifreModal");
    if (idEl)    idEl.value    = id;
    if (kadiEl)  kadiEl.value  = kadi;
    if (isimEl)  isimEl.innerText = "Operatör: " + kadi;
    if (modalEl) modalEl.style.display = "flex";
}

function yoneticiRaporuCek() {
    const kutu   = document.getElementById("ai_rapor_kutusu");
    const icerik = document.getElementById("ai_rapor_icerik");
    const baslik = document.getElementById("ai_rapor_baslik");
    if (kutu)   kutu.style.display = "block";
    if (baslik) baslik.innerText = "🧠 Gemini AI Tehdit İstihbarat Raporu:";
    if (icerik) icerik.innerHTML = "<span style='color:var(--text-muted);'><i>Gemini AI analiz yapıyor... ⏳</i></span>";
    fetch("/ai_rapor_uret", { cache: "no-store" })
        .then(r => r.json())
        .then(data => { if (icerik) icerik.innerHTML = data.rapor || "<i>Rapor boş geldi.</i>"; })
        .catch(() => { if (icerik) icerik.innerHTML = "<span style='color:var(--danger);'>⚠️ Gemini bağlantı hatası.</span>"; });
}

function agDedektifiCalistir() {
    const modal      = document.getElementById("dedektifModal");
    const sonucAlani = document.getElementById("dedektif_sonuc_alani");
    if (modal)      modal.style.display = "flex";
    if (sonucAlani) sonucAlani.innerHTML = "<div style='text-align:center;color:var(--warning);padding:20px;'><i>Analiz ediliyor... ⏳</i></div>";
    fetch("/ag_dedektifi", { cache: "no-store" })
        .then(r => r.json())
        .then(data => {
            if (!sonucAlani) return;
            if (data.hata) { sonucAlani.innerHTML = `<div style="color:var(--danger);padding:20px;">⚠️ Hata: ${data.hata}</div>`; return; }
            if (!data.degisimler || data.degisimler.length === 0) { sonucAlani.innerHTML = "<div style='text-align:center;padding:30px;color:var(--success);'>🎉 Sistem stabil.</div>"; return; }
            let html = "";
            data.degisimler.forEach(d => {
                html += `<div style="background:var(--bg-dark);border:1px solid var(--border-color);border-radius:8px;padding:15px;margin-bottom:15px;"><h4 style="margin:0 0 10px 0;color:var(--info);">🖥️ ${d.ip}</h4><ul style="list-style-type:none;padding:0;margin:0;font-size:13px;">`;
                (d.yeni_portlar || []).forEach(p => { html += `<li style="padding:8px;border-left:3px solid var(--danger);margin-bottom:5px;"><b style="color:var(--danger);">[+] YENİ AÇILAN:</b> Port ${p.port} (${p.servis})</li>`; });
                (d.kapanan_portlar || []).forEach(p => { html += `<li style="padding:8px;border-left:3px solid var(--text-muted);margin-bottom:5px;"><b style="color:var(--text-muted);">[-] KAPANAN:</b> Port ${p.port} (${p.servis})</li>`; });
                html += "</ul></div>";
            });
            sonucAlani.innerHTML = html;
        });
}

// ── TOPLU İŞLEM FONKSİYONLARI ────────────────────────────────────────────────

/**
 * Bir tablodaki master checkbox'a bağlı satır checkbox'larını toplu seçer/kaldırır.
 * Yalnızca görünür satırları etkiler (filtre uygulandıktan sonra gizlenenler dahil değil).
 *
 * @param {HTMLInputElement} masterCb - thead'deki master checkbox
 */
function tumKlasoruSec(masterCb) {
    const table = masterCb ? masterCb.closest("table") : null;
    if (!table) return;
    table.querySelectorAll(".satir-secici").forEach(cb => {
        const satir = cb.closest("tr");
        // Yalnızca görünür satırları etkile
        if (satir && satir.style.display !== "none") {
            cb.checked = masterCb.checked;
        }
    });
    secimKontrol();
}

/**
 * YENİ: Sayfadaki TÜM görünür satırlardaki checkbox'ları seçer veya kaldırır.
 * Filtrelenmiş (görünür) kayıtların tümünü tek tıkla seçmek için kullanılır.
 *
 * @param {boolean} secili - true: tümünü seç, false: seçimi kaldır
 */
function tumSayfayiSec(secili) {
    // Sadece ekranda açık olan (aktif) sekmeyi bul
    const aktifTab = document.querySelector(".tab-icerik[style*='display: block']") || document;
    
    aktifTab.querySelectorAll(".satir-secici").forEach(cb => {
        const satir = cb.closest("tr");
        if (satir && satir.style.display !== "none") {
            cb.checked = secili;
        }
    });

    aktifTab.querySelectorAll("th input[type='checkbox']").forEach(master => {
        master.checked = secili;
    });

    secimKontrol();
}

/**
 * Seçili checkbox sayısını sayar ve Toplu İşlem Çubuğu görünürlüğünü günceller.
 * Her checkbox onChange event'inde çağrılır.
 */
function secimKontrol() {
    const aktifTab = document.querySelector(".tab-icerik[style*='display: block']") || document;
    const secili = aktifTab.querySelectorAll(".satir-secici:checked").length;
    
    // Yalnızca ekranda gizlenmemiş (display != none) satırları say
    let gercekGorunen = 0;
    aktifTab.querySelectorAll(".satir-secici").forEach(cb => {
        if (cb.closest("tr") && cb.closest("tr").style.display !== "none") {
            gercekGorunen++;
        }
    });

    // Ana siyah bar (Ekranın en altından çıkan)
    const bar = document.getElementById("topluIslemBar");
    const sayac = document.getElementById("secilenSayac");

    if (bar) bar.style.display = secili > 0 ? "flex" : "none";
    if (sayac) sayac.innerText = secili;

    // ── Arşiv Sekmesi "Tümünü Seç" Barı ──
    const tumSayfaBarArsiv = document.getElementById("tumSayfaSecBar");
    const gorunenElArsiv = document.getElementById("gorunenSatirSayisi");
    const arsivAktif = document.getElementById("TabArsiv")?.style.display !== "none";

    if (tumSayfaBarArsiv) {
        tumSayfaBarArsiv.style.display = (arsivAktif && gercekGorunen > 0) ? "flex" : "none";
        if (gorunenElArsiv) gorunenElArsiv.innerText = gercekGorunen;
    }

    // ── Güncel Tarama Sekmesi "Tümünü Seç" Barı (YENİ) ──
    const tumSayfaBarCanli = document.getElementById("tumSayfaSecBarCanli");
    const gorunenElCanli = document.getElementById("gorunenSatirSayisiCanli");
    const canliAktif = document.getElementById("TabCanliSonuc")?.style.display !== "none";

    if (tumSayfaBarCanli) {
        tumSayfaBarCanli.style.display = (canliAktif && gercekGorunen > 0) ? "flex" : "none";
        if (gorunenElCanli) gorunenElCanli.innerText = gercekGorunen;
    }
}


function topluIslemKapat() {
    document.querySelectorAll(".satir-secici:checked, th input[type='checkbox']").forEach(cb => {
        cb.checked = false;
    });
    secimKontrol();
}

/**
 * Toplu Aksiyon Modal'ını açar.
 * Modal sayacını günceller ve önceki sonuç mesajını temizler.
 */
function topluModalAc() {
    const modal  = document.getElementById("topluModal");
    const sayac  = document.getElementById("topluModalSayac");
    const sonuc  = document.getElementById("topluSonucMesaj");
    const secili = document.querySelectorAll(".satir-secici:checked").length;

    if (sayac) sayac.innerText = secili;
    if (sonuc) { sonuc.style.display = "none"; sonuc.innerHTML = ""; }
    if (modal) modal.style.display = "flex";
}

/**
 * YENİ: Modal açmadan tek tıkla hızlı durum ataması yapar.
 * Çubuktaki "Çözüldü Yap" ve "Risk Kabulü" butonları bunu kullanır.
 *
 * @param {string} durum - Uygulanacak durum değeri
 */
function topluHizliUygula(durum) {
    const seciliSatirlar = document.querySelectorAll(".satir-secici:checked");
    if (seciliSatirlar.length === 0) return;

    if (!confirm(`${seciliSatirlar.length} kayıt "${durum}" olarak işaretlenecek. Onaylıyor musunuz?`)) return;

    const kayitlar = Array.from(seciliSatirlar).map(cb => ({
        ip:   cb.getAttribute("data-ip")   || "",
        port: cb.getAttribute("data-port") || "",
    }));

    const payload = {
        kayitlar: kayitlar,
        durum:    durum,
        risk:     "DEGISMEZ",
        etiket:   "DEGISMEZ",
        notlar:   "",
        csrf_token: getCsrfToken()
    };

    fetch("/toplu_guncelle", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken":  getCsrfToken(),
        },
        body: JSON.stringify(payload),
    })
    .then(r => r.json())
    .then(data => {
        if (data.durum === "basarili") {
            // Başarı: sayfayı yenile
            window.location.href = "/?sekme=TabArsiv&mesaj=" +
                encodeURIComponent(`${data.guncellenen || seciliSatirlar.length} kayıt "${durum}" yapıldı.`);
        } else {
            alert("Hata: " + (data.hata || "Bilinmeyen hata"));
        }
    })
    .catch(err => {
        alert("Bağlantı hatası: " + err.message);
    });
}

/**
 * Modal formunu submit eder.
 * Seçili satırları ve DEGISMEZ olmayan form değerlerini /toplu_guncelle'ye POST atar.
 *
 * @param {Event} event - form submit event'i
 */
function topluKaydet(event) {
    if (event) event.preventDefault();

    const seciliSatirlar = document.querySelectorAll(".satir-secici:checked");
    if (seciliSatirlar.length === 0) return;

    // ── Seçili satırların ip + port verisini topla ──────────────────────────
    const kayitlar = Array.from(seciliSatirlar).map(cb => ({
        ip:   cb.getAttribute("data-ip")   || "",
        port: cb.getAttribute("data-port") || "",
    }));

    // ── Form değerlerini oku ─────────────────────────────────────────────────
    const y_durum  = document.getElementById("toplu_durum")?.value  || "DEGISMEZ";
    const y_risk   = document.getElementById("toplu_risk")?.value   || "DEGISMEZ";
    const etiketRaw = (document.getElementById("toplu_etiket")?.value || "").trim();
    const y_notlar = (document.getElementById("toplu_not")?.value   || "").trim();


    const y_etiket = etiketRaw === "__TEMIZLE__" ? "TEMIZLE"
                   : etiketRaw !== ""             ? etiketRaw
                   :                               "DEGISMEZ";

    const payload = { 
        kayitlar: kayitlar, 
        durum: y_durum, 
        risk: y_risk, 
        etiket: y_etiket, 
        notlar: y_notlar, 
        csrf_token: getCsrfToken() 
    };

    // ── Loading state ────────────────────────────────────────────────────────
    const btn    = document.getElementById("topluKaydetBtn");
    const sonuc  = document.getElementById("topluSonucMesaj");
    if (btn) { btn.disabled = true; btn.innerHTML = "⏳ Güncelleniyor..."; }
    if (sonuc) { sonuc.style.display = "none"; }

    // ── Fetch POST ───────────────────────────────────────────────────────────
    fetch("/toplu_guncelle", {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken":  getCsrfToken(),
        },
        body: JSON.stringify(payload),
    })
    .then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.json();
    })
    .then(data => {
        if (data.durum === "basarili") {
            // Başarı mesajı göster
            if (sonuc) {
                sonuc.style.display    = "block";
                sonuc.style.background = "rgba(16,185,129,0.1)";
                sonuc.style.color      = "var(--success)";
                sonuc.style.border     = "1px solid var(--success)";
                sonuc.innerHTML        = `✅ ${data.guncellenen || seciliSatirlar.length} kayıt başarıyla güncellendi.`;
            }
            // 1.2 saniye sonra sayfayı yenile (kullanıcı mesajı okusun)
            setTimeout(() => {
                window.location.href = "/?sekme=TabArsiv&mesaj=" +
                    encodeURIComponent(`${data.guncellenen || kayitlar.length} kayıt güncellendi.`);
            }, 1200);
        } else {
            throw new Error(data.hata || "Bilinmeyen hata");
        }
    })
    .catch(err => {
        // Hata: butonu tekrar aktif et ve hata mesajı göster
        if (btn) { btn.disabled = false; btn.innerHTML = "💾 SEÇİLEN KAYITLARA UYGULA"; }
        if (sonuc) {
            sonuc.style.display    = "block";
            sonuc.style.background = "rgba(239,68,68,0.1)";
            sonuc.style.color      = "var(--danger)";
            sonuc.style.border     = "1px solid var(--danger)";
            sonuc.innerHTML        = `⚠️ Hata: ${err.message}`;
        }
    });
}

// ── Seçim & Tablo Yardımcıları ────────────────────────────────────────────────

function tumKlasoruSec_wrapper(masterCb) {
    // Geriye dönük uyumluluk için alias
    tumKlasoruSec(masterCb);
}

// ── Diğer Mevcut Fonksiyonlar (değişmeden korundu) ───────────────────────────

function cvssSkoCek() {
    const btn = document.getElementById("btn_cvss_cek");
    if (!btn) return;
    const cveId = btn.getAttribute("data-cve");
    if (!cveId) return;
    btn.disabled = true;
    btn.textContent = "⏳ Sorgulanıyor...";
    fetch(`/cve_detay?cve=${encodeURIComponent(cveId)}`, { cache: "no-store" })
        .then(r => r.json())
        .then(d => {
            btn.disabled = false; btn.textContent = "📊 CVSS Skoru";
            if (d.hata) { alert(d.hata); return; }
            const siddetRenk = { CRITICAL: "#EF4444", HIGH: "#F59E0B", MEDIUM: "#0EA5E9", LOW: "#10B981" }[(d.siddet || "").toUpperCase()] || "#94A3B8";
            const panel = document.createElement("div");
            panel.id = "cvss_panel";
            panel.style.cssText = "margin-top:12px;background:rgba(0,0,0,.25);border-radius:8px;padding:14px;border:1px solid rgba(255,255,255,.07);margin-bottom:15px;";
            panel.innerHTML = `
                <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:12px;align-items:center;">
                    <div style="text-align:center;background:rgba(0,0,0,.3);border-radius:8px;padding:10px 20px;">
                        <div style="font-size:32px;font-weight:900;color:${siddetRenk};">${d.skor || "N/A"}</div>
                        <div style="font-size:11px;color:${siddetRenk};font-weight:700;">${d.siddet || "N/A"}</div>
                    </div>
                    <div style="flex:1;min-width:180px;"><div style="font-size:11px;color:#94A3B8;margin-bottom:4px;">CVSS Vektörü:</div><code style="font-size:11px;color:#38BDF8;word-break:break-all;">${d.vektor || "N/A"}</code></div>
                </div>
                <div style="font-size:12.5px;color:#CBD5E1;line-height:1.55;background:rgba(0,0,0,.2);padding:10px;border-radius:6px;">${d.aciklama || "Açıklama bulunamadı."}</div>`;
            const eskiPanel = document.getElementById("cvss_panel");
            if (eskiPanel) eskiPanel.remove();
            const aciklamaEl = document.getElementById("akilli_aciklama");
            if (aciklamaEl) aciklamaEl.parentNode.insertBefore(panel, aciklamaEl);
        })
        .catch(() => { btn.disabled = false; btn.textContent = "📊 CVSS Skoru"; });
}

function islemModaliniAc(ip, port, servis, versiyon, risk, durum, etiket) {
    ip = String(ip || ""); port = String(port || ""); servis = String(servis || "");
    versiyon = String(versiyon || ""); risk = String(risk || ""); durum = String(durum || "Açık"); etiket = String(etiket || "");

    const temizRisk = risk.includes("TEHLİKE") ? "🚨 TEHLİKE (CVE)"
                    : risk.includes("KRİTİK")   ? "⚠️ KRİTİK"
                    : risk.includes("BİLGİ")     ? "ℹ️ BİLGİ"
                    : "Güvenli";
    const isCVE = versiyon.includes("CVE-") || risk.includes("TEHLİKE") || risk.includes("KRİTİK") || port === "ZAFİYET";

    let aciklama = "<strong>🔍 Zafiyetin Sebebi ve Etki Analizi:</strong><br>Açık ve doğrudan erişilebilir portlar, saldırganların kurumsal ağa sızmak için kullandığı temel vektörlerdir.";
    let cozum = `<li><b>1. Servis Doğrulaması:</b> <code>${port}</code> numaralı portta çalışan <code>${servis}</code> servisinin gerekli olup olmadığını tespit edin.</li><li><b>2. Firewall:</b> Sadece yetkili IP bloklarına izin verin.</li>`;

    const p = port.toLowerCase(); const s = servis.toLowerCase(); const v = versiyon.toLowerCase();
    if (v.includes("ms17-010") || v.includes("wannacry")) {
        aciklama = "<strong>🚨 KRİTİK TEHDİT (MS17-010 EternalBlue / Ransomware):</strong><br>SMBv1 protokolündeki bellek bozulması açığı tespit edildi.";
        cozum = `<li><b>1. İzolasyon:</b> Etkilenen cihazı derhal kurum ağından izole edin.</li><li><b>2. Yama:</b> <code>MS17-010</code> yamalarını eksiksiz kurun.</li><li><b>3. SMBv1 Yasaklanması:</b> GPO üzerinden SMBv1 kullanımını devre dışı bırakın.</li>`;
    } else if (v.includes("log4j") || v.includes("cve-2021-44228")) {
        aciklama = "<strong>🚨 KRİTİK TEHDİT (Log4Shell / Uzaktan Kod Çalıştırma):</strong><br>Apache Log4j kütüphanesinde RCE zafiyeti bulunmaktadır.";
        cozum = `<li><b>1. Sürüm Yükseltme:</b> Log4j bileşenini acilen <code>2.17.1</code> sürümüne yükseltin.</li><li><b>2. WAF:</b> Engelleme kurallarını aktif edin.</li>`;
    } else if (p === "3389" || s.includes("rdp")) {
        aciklama = "<strong>🚨 KRİTİK TEHDİT (Açık RDP):</strong><br>RDP servisinin açık olduğu görüldü. Brute-Force sömürülebilir.";
        cozum = `<li><b>1. Ağ İzolasyonu:</b> RDP portunu dış internete kapatın. Sadece VPN ile izin verin.</li><li><b>2. NLA:</b> Network Level Authentication'ı zorunlu hale getirin.</li>`;
    }

    const safePort    = port.replace(/'/g, "\\'");
    const safeServis  = servis.replace(/'/g, "\\'");
    const safeVersiyon = versiyon.replace(/'/g, "\\'");

    if (isCVE) {
        const modal = document.getElementById("cveModal");
        if (!modal) return;
        document.getElementById("cve_form_ip").value = ip;
        document.getElementById("cve_form_port").value = port;
        document.getElementById("cve_form_risk_gizli").value = temizRisk;
        document.getElementById("cve_form_risk_gosterge").value = temizRisk;
        document.getElementById("cve_form_etiket").value = etiket;
        const cveMatch = versiyon.match(/CVE-\d{4}-\d{4,}/i);
        if (cveMatch) {
            const cveKodu = cveMatch[0].toUpperCase();
            const cvssBtn = document.getElementById("btn_cvss_cek");
            if (cvssBtn) cvssBtn.setAttribute("data-cve", cveKodu);
            document.getElementById("cve_baslik").innerHTML = `IP: ${ip} | Port: ${port} (${servis || "Bilinmiyor"})`;
        } else {
            document.getElementById("cve_baslik").innerText = `IP: ${ip} | Port: ${port} (${servis || "Bilinmiyor"})`;
        }
        const akilliKutu = document.getElementById("akilli_aciklama");
        if (akilliKutu) {
            akilliKutu.innerHTML = `
                <div style="margin-bottom:20px;padding-bottom:10px;border-bottom:1px solid var(--border-color);">
                    <p style="color:var(--text-main);font-size:13.5px;margin:0 0 18px 0;line-height:1.6;background:rgba(0,0,0,0.4);padding:15px;border-radius:8px;border-left:4px solid var(--warning);">${aciklama}</p>
                    <h5 style="color:var(--success);margin:0 0 10px 0;font-size:14px;">Operasyonel Adımlar:</h5>
                    <ul style="color:var(--text-main);font-size:13.5px;margin:0;padding-left:22px;line-height:1.7;">${cozum}</ul>
                </div>
                <div id="ai_ek_analiz" style="padding-top:5px;">
                    <button type="button" class="btn btn-mor" onclick="window.ai_buluta_sor('${safePort}','${safeServis}','${safeVersiyon}','ai_ek_analiz')" style="width:100%;padding:14px;">&#129504; Gemini AI ile Analiz Et</button>
                </div>`;
        }
        modal.style.display = "flex";
    } else {
        const modal = document.getElementById("aksiyonModal");
        if (!modal) return;
        document.getElementById("basit_ip").value = ip;
        document.getElementById("basit_port").value = port;
        document.getElementById("basit_form_risk").value = temizRisk;
        document.getElementById("basit_form_etiket").value = etiket;
        const akilliKutu = document.getElementById("basit_akilli_aciklama");
        if (akilliKutu) {
            akilliKutu.innerHTML = `
                <div style="margin-bottom:20px;padding-bottom:10px;border-bottom:1px solid var(--border-color);">
                    <p style="color:var(--text-main);font-size:13.5px;margin:0 0 18px 0;line-height:1.6;background:rgba(0,0,0,0.4);padding:15px;border-radius:8px;border-left:4px solid var(--warning);">${aciklama}</p>
                    <h5 style="color:var(--success);margin:0 0 10px 0;font-size:14px;">Operasyonel Adımlar:</h5>
                    <ul style="color:var(--text-main);font-size:13.5px;margin:0;padding-left:22px;line-height:1.7;">${cozum}</ul>
                </div>
                <div id="basit_ai_ek_analiz" style="padding-top:5px;">
                    <button type="button" class="btn btn-mor" onclick="window.ai_buluta_sor('${safePort}','${safeServis}','${safeVersiyon}','basit_ai_ek_analiz')" style="width:100%;padding:14px;">&#129504; Gemini AI ile Analiz Et</button>
                </div>`;
        }
        modal.style.display = "flex";
    }
}

window.cveVeyaBasitAc = function(element) {
    if (window.getSelection) window.getSelection().removeAllRanges();
    islemModaliniAc(
        element.getAttribute("data-ip"), element.getAttribute("data-port"),
        element.getAttribute("data-servis"), element.getAttribute("data-versiyon"),
        element.getAttribute("data-risk"), element.getAttribute("data-durum"),
        element.getAttribute("data-etiket")
    );
};

function ai_buluta_sor(port, servis, versiyon, hedefId) {
    hedefId = hedefId || "ai_ek_analiz";
    const hedefEl = document.getElementById(hedefId);
    if (!hedefEl) return;
    hedefEl.innerHTML = "<div style='display:flex;align-items:center;gap:10px;color:var(--text-muted);padding:10px 0;'><span>⏳</span><i>Gemini AI analiz yapıyor...</i></div>";
    const fd = new FormData();
    fd.append("port",       String(port     || "-").trim());
    fd.append("servis",     String(servis   || "-").trim());
    fd.append("versiyon",   String(versiyon || "-").trim());
    fd.append("csrf_token", getCsrfToken());
    fetch("/ai_analiz", { method: "POST", body: fd })
        .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); })
        .then(data => {
            if (!hedefEl) return;
            hedefEl.innerHTML = data.cevap
                ? `<div style="color:var(--text-main);font-size:13px;line-height:1.7;padding:10px 0;">${data.cevap}</div>`
                : "<i>AI yanıt vermedi.</i>";
        })
        .catch(err => {
            if (hedefEl) hedefEl.innerHTML = `<span style='color:var(--danger);'>⚠️ AI bağlantısı kurulamadı: ${err.message}</span>`;
        });
}

window.grafikBaslat = function() {
    if (window.grafiklerCizildi || typeof Chart === "undefined") return;
    const sd = window.SERVER_DATA || {};
    const ctxDonut = document.getElementById("riskGrafigi");
    if (ctxDonut && !Chart.getChart(ctxDonut)) {
        new Chart(ctxDonut, {
            type: "doughnut",
            data: { labels: ["Açık", "Çözüldü", "Kabul", "FP"], datasets: [{ data: [sd.bekleyen_acik || 0, sd.cozuldu || 0, sd.kabul || 0, sd.fp || 0], backgroundColor: ["#EF4444", "#10B981", "#F59E0B", "#64748B"], borderWidth: 0 }] },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, cutout: "75%" }
        });
    }
    const ctxBar = document.getElementById("barGrafigi");
    if (ctxBar && !Chart.getChart(ctxBar)) {
        new Chart(ctxBar, {
            type: "bar",
            data: { labels: ["Kritik", "Yüksek", "Bilgi", "Güvenli"], datasets: [{ data: [sd.tehlike || 0, sd.kritik || 0, sd.bilgi || 0, sd.guvenli || 0], backgroundColor: ["#EF4444", "#F59E0B", "#0EA5E9", "#10B981"], borderRadius: 4 }] },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } }, scales: { y: { grid: { color: "#1E293B" } }, x: { grid: { display: false } } } }
        });
    }
    window.grafiklerCizildi = true;
};

// ── Global Export ─────────────────────────────────────────────────────────────

window.nmapKutusunaIsle        = nmapKutusunaIsle;
window.hizliTara               = hizliTara;
window.otoTaramaGorselGuncelle = otoTaramaGorselGuncelle;
window.taramaBaslatJS          = taramaBaslatJS;
window.taramaDurdurJS          = taramaDurdurJS;
window.havuzdanSilJS           = havuzdanSilJS;
window.adminSifreModalAc       = adminSifreModalAc;
window.yoneticiRaporuCek       = yoneticiRaporuCek;
window.agDedektifiCalistir     = agDedektifiCalistir;
// ── Toplu işlem
window.tumKlasoruSec           = tumKlasoruSec;
window.tumSayfayiSec           = tumSayfayiSec;
window.secimKontrol            = secimKontrol;
window.topluIslemKapat         = topluIslemKapat;
window.topluModalAc            = topluModalAc;
window.topluKaydet             = topluKaydet;
window.topluHizliUygula        = topluHizliUygula;
// ──
window.cvssSkoCek              = cvssSkoCek;
window.ai_buluta_sor           = ai_buluta_sor;

// ── DÜZELTME: _tab_cozum.html playbook kartları bu fonksiyonu çağırıyor ama
//    hiç tanımlanmamıştı. Kartlara tıklanınca modal açılmıyordu.
window.akilliCozumUret = function(port, servis, versiyon, risk) {
    islemModaliniAc('', port, servis, versiyon, risk, 'Açık', '');
};

document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("tr[data-ip]").forEach(satir => {
        satir.style.cursor = "pointer";
        satir.ondblclick   = function() { window.cveVeyaBasitAc(this); };
    });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") {
            document.querySelectorAll(".modal").forEach(m => { m.style.display = "none"; });
            const sagTik = document.getElementById("ozelSagTik");
            if (sagTik) sagTik.style.display = "none";
        }
    });
    document.addEventListener("click", (e) => {
        const dropdown = document.querySelector(".profil-dropdown");
        const profilBtn = document.querySelector(".profil-btn");
        if (dropdown && profilBtn && !profilBtn.contains(e.target)) dropdown.classList.remove("goster");
        const sagTik = document.getElementById("ozelSagTik");
        if (sagTik && !sagTik.contains(e.target)) sagTik.style.display = "none";
    });
    if (typeof window.grafikBaslat === "function") window.grafikBaslat();
    //if (typeof window.SLAHesapla  === "function") window.SLAHesapla();
});

    document.addEventListener("click", function(e) {
    const btn = e.target.closest(".ai-analiz-btn");
    if (btn) {
        window.ai_buluta_sor(
            btn.dataset.port,
            btn.dataset.servis,
            btn.dataset.versiyon
        );
    }
});

