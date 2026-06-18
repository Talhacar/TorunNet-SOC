/*
TorunNet SOC - Ana JavaScript Kontrolcüsü
UI/UX, Arama, Sekme geçişleri, Temalar, CVSS API
*/

document.addEventListener("DOMContentLoaded", () => {
    // Sekme Yönlendirmesi
    const urlParams = new URLSearchParams(window.location.search);
    const urlSekme = urlParams.get('sekme');
    if (urlSekme) {
        setTimeout(() => {
            sekmeAc(null, urlSekme);
            const cleanUrl = window.location.protocol + "//" + window.location.host + window.location.pathname;
            window.history.replaceState({path: cleanUrl}, '', cleanUrl);
        }, 50);
    } else {
        // HİÇBİR YERE TIKLANMADIYSA OTOMATİK DASHBOARD'U AÇ (BOŞ EKRAN HATASI ÇÖZÜMÜ)
        sekmeAc(null, 'TabDashboard');
    }

    // Arama Kutuları
    document.querySelectorAll('.arama-kutusu').forEach(input => { 
        input.addEventListener('keydown', function (e) { if (e.key === 'Enter') { e.preventDefault(); } }); 
    });

    // Escape listener for modals
    document.addEventListener('keydown', function (event) { 
        if (event.key === "Escape") { 
            document.querySelectorAll('.modal').forEach(m => m.style.display = 'none'); 
            const sagTik = document.getElementById("ozelSagTik"); 
            if (sagTik) sagTik.style.display = "none"; 
        } 
    });

    window.addEventListener('scroll', function () { 
        const sagTik = document.getElementById("ozelSagTik"); 
        if (sagTik) sagTik.style.display = "none"; 
    }, true);

    // Dış tıklamalar
    document.addEventListener("click", function (event) {
        const menu = document.getElementById('solMenu');
        const hamburgerBtn = document.querySelector('.hamburger-btn');
        if (window.innerWidth <= 900 && menu && menu.classList.contains('aktif')) {
            if (!menu.contains(event.target) && hamburgerBtn && !hamburgerBtn.contains(event.target)) {
                menu.classList.remove('aktif');
                const kapatBtn = document.getElementById('mobilMenuKapatBtn');
                if (kapatBtn) kapatBtn.style.display = 'none';
            }
        }
        const el = document.getElementById('profilDropdown');
        if (el && el.classList.contains('goster') && !event.target.closest('.sag-ust-menu')) { 
            el.classList.remove('goster'); 
            setTimeout(() => el.style.display = 'none', 300); 
        }
    });

    // Progress barlar başlangıç
    document.querySelectorAll('.w-dynamic').forEach(el => el.style.width = el.getAttribute('data-width') + '%');
    
    // SLA Taraması
    SLAHesapla();
});

function toggleTheme() {
    let body = document.body;
    let current = body.getAttribute('data-theme') || 'dark';
    let next = (current === 'dark') ? 'light' : 'dark';
    body.setAttribute('data-theme', next);
    const themeBtn = document.getElementById('themeIconBtn');
    if(themeBtn) themeBtn.innerText = (next === 'light') ? '🌙' : '☀️';
    localStorage.setItem('torunnet_theme', next);
    
    if (typeof window.grafiklerCizildi !== 'undefined') window.grafiklerCizildi = false;
    if (typeof Chart !== 'undefined') {
        Chart.defaults.color = next === 'dark' ? '#94A3B8' : '#475569';
        if (document.getElementById('TabDashboard') && document.getElementById('TabDashboard').style.display === 'block') {
            const ctxD = document.getElementById('riskGrafigi');
            const ctxB = document.getElementById('barGrafigi');
            if (Chart.getChart(ctxD)) Chart.getChart(ctxD).destroy();
            if (Chart.getChart(ctxB)) Chart.getChart(ctxB).destroy();
            if(window.grafikBaslat) window.grafikBaslat();
        }
    }
}

function sekmeAc(evt, sekmeAdi) {
    if(typeof topluIslemKapat === "function") topluIslemKapat();
    let hedefTab = document.getElementById(sekmeAdi);
    if (!hedefTab) { sekmeAdi = 'TabDashboard'; hedefTab = document.getElementById(sekmeAdi); }
    if(!hedefTab) return; 

    const tabicerik = document.getElementsByClassName("tab-icerik");
    for (let i = 0; i < tabicerik.length; i++) tabicerik[i].style.display = "none";
    
    const tablinks = document.getElementsByClassName("menu-btn");
    for (let i = 0; i < tablinks.length; i++) tablinks[i].classList.remove("active");

    if (evt && evt.currentTarget) { evt.currentTarget.classList.add("active"); }
    else { const aktifBtn = document.getElementById(sekmeAdi + 'Btn'); if (aktifBtn) aktifBtn.classList.add("active"); }

    if (window.innerWidth <= 900) {
        const menu = document.getElementById('solMenu');
        if (menu) menu.classList.remove('aktif');
        const kapatBtn = document.getElementById('mobilMenuKapatBtn');
        if (kapatBtn) kapatBtn.style.display = 'none';
    }

    setTimeout(() => {
        hedefTab.style.display = "block";
        if (sekmeAdi === 'TabDashboard' && window.grafikBaslat) { 
            setTimeout(window.grafikBaslat, 40); 
        }
    }, 10);
}

function modalKapat(id) { document.getElementById(id).style.display = "none"; }

function profilDropdownAc(e) {
    e.stopPropagation();
    const el = document.getElementById('profilDropdown');
    if (!el) return;
    if (el.classList.contains('goster')) { el.classList.remove('goster'); setTimeout(() => el.style.display = 'none', 300); } 
    else { el.style.display = 'flex'; setTimeout(() => el.classList.add('goster'), 10); }
}

function mobilMenuAc() {
    const menu = document.getElementById('solMenu');
    const kapatBtn = document.getElementById('mobilMenuKapatBtn');
    if(!menu) return;
    menu.classList.toggle('aktif');
    if (menu.classList.contains('aktif') && window.innerWidth <= 900) { if(kapatBtn) kapatBtn.style.display = 'block'; } 
    else { if(kapatBtn) kapatBtn.style.display = 'none'; }
}

function tabloAra(inputId, tableId) {
    const input = document.getElementById(inputId);
    if(!input) return;
    const filter = input.value.toLocaleUpperCase('tr-TR').trim();
    const table = document.getElementById(tableId);
    if (!table) return;
    const trs = table.getElementsByTagName("tr");
    let bulundu = false;
    for (let i = 1; i < trs.length; i++) {
        const textContent = trs[i].textContent || trs[i].innerText;
        let eslesti = false;
        if (filter.includes(',')) {
            const parcalar = filter.split(',').map(p => p.trim()).filter(p => p);
            eslesti = parcalar.some(p => textContent.toLocaleUpperCase('tr-TR').includes(p));
        } else {
            eslesti = textContent.toLocaleUpperCase('tr-TR').indexOf(filter) > -1;
        }
        trs[i].style.display = eslesti ? "" : "none";
        if (eslesti) bulundu = true;
    }
    let uyari = document.getElementById(tableId + '_uyari');
    if (!uyari) {
        uyari = document.createElement('div'); uyari.id = tableId + '_uyari';
        uyari.style = 'text-align: center; padding: 30px; color: var(--danger); font-weight: bold; background: rgba(239,68,68,0.1); border: 1px dashed var(--danger); border-radius: 8px; margin-top: 15px;';
        table.parentNode.appendChild(uyari);
    }
    if (!bulundu && trs.length > 1) { uyari.innerHTML = '❌ Aradığınız kriterlere uygun kayıt bulunamadı!'; uyari.style.display = 'block'; table.style.display = 'none'; } 
    else { uyari.style.display = 'none'; table.style.display = 'table'; }
}

function akordeonAra(inputId, containerId) {
    const filter = document.getElementById(inputId).value.toLocaleUpperCase('tr-TR').trim();
    const container = document.getElementById(containerId);
    if(!container) return;
    const items = container.getElementsByClassName('akordeon-item');
    let genelBulundu = false;

    for (let i = 0; i < items.length; i++) {
        const baslik = items[i].querySelector('.akordeon-baslik');
        const icerik = items[i].querySelector('.akordeon-icerik');
        const baslikText = baslik.textContent || baslik.innerText;

        let baslikEslesti = filter.includes(',') ? filter.split(',').map(p => p.trim()).filter(p => p).some(p => baslikText.toLocaleUpperCase('tr-TR').includes(p)) : baslikText.toLocaleUpperCase('tr-TR').indexOf(filter) > -1;
        const satirlar = icerik.querySelectorAll('table tr');
        let cihazGoster = baslikEslesti;

        for (let j = 1; j < satirlar.length; j++) {
            const satirText = satirlar[j].textContent || satirlar[j].innerText;
            let satirEslesti = filter.includes(',') ? filter.split(',').map(p => p.trim()).filter(p => p).some(p => satirText.toLocaleUpperCase('tr-TR').includes(p)) : satirText.toLocaleUpperCase('tr-TR').indexOf(filter) > -1;

            if (baslikEslesti || filter === "") { satirlar[j].style.display = ""; } 
            else { satirlar[j].style.display = satirEslesti ? "" : "none"; if (satirEslesti) cihazGoster = true; }
        }

        items[i].style.display = cihazGoster ? "" : "none";
        if (cihazGoster) genelBulundu = true;
        if (!baslikEslesti && cihazGoster && filter !== "") { baslik.classList.add('aktif'); icerik.classList.add('goster'); } 
        else if (filter === "") { baslik.classList.remove('aktif'); icerik.classList.remove('goster'); }
    }

    let uyari = document.getElementById(containerId + '_uyari');
    if (!uyari) { uyari = document.createElement('div'); uyari.id = containerId + '_uyari'; uyari.style = 'text-align: center; padding: 30px; color: var(--danger); margin-top: 15px;'; container.appendChild(uyari); }
    if (!genelBulundu && items.length > 0 && filter !== "") { uyari.innerHTML = '❌ Hedef bulunamadı: "' + filter + '"'; uyari.style.display = 'block'; } 
    else { uyari.style.display = 'none'; }
}

function arsivAra(inputId, containerId) {
    let filter = document.getElementById(inputId).value.toLocaleUpperCase('tr-TR').trim();
    const isOzelFiltre = (filter === 'BEKLEYEN_OZELLIKLI');
    const container = document.getElementById(containerId);
    if(!container) return;
    let genelBulundu = false;

    const klasorler = container.getElementsByClassName('grup-klasoru');
    for (let i = 0; i < klasorler.length; i++) {
        let klasorGoster = false;
        const baslik = klasorler[i].querySelector('.grup-baslik-btn');
        const baslikMetni = baslik ? (baslik.textContent || baslik.innerText).toLocaleUpperCase('tr-TR') : "";
        let baslikEslesti = false;
        if (!isOzelFiltre && filter !== "") { baslikEslesti = filter.includes(',') ? filter.split(',').map(p => p.trim()).filter(p => p).some(p => baslikMetni.includes(p)) : baslikMetni.indexOf(filter) > -1; }

        const satirlar = klasorler[i].getElementsByClassName('tablo-satiri');
        for (let j = 0; j < satirlar.length; j++) {
            const riskHucresi = satirlar[j].querySelector('td:nth-child(6)');
            const durumHucresi = satirlar[j].querySelector('td:nth-child(7)');
            let eslesti = false;

            if (riskHucresi && durumHucresi) {
                const riskTxt = riskHucresi.textContent || riskHucresi.innerText;
                const durumTxt = durumHucresi.textContent || durumHucresi.innerText;
                const gizliIp = satirlar[j].getAttribute('data-ip') || "";
                const gizliEtiket = satirlar[j].getAttribute('data-etiket') || "";
                const textContent = (satirlar[j].textContent || satirlar[j].innerText) + " " + gizliIp + " " + gizliEtiket;

                if (isOzelFiltre) { 
                    if (durumTxt.includes('Açık') && !riskTxt.includes('Güvenli') && !riskTxt.includes('BİLGİ')) { eslesti = true; } 
                }
                else if (filter.includes(',')) { eslesti = filter.split(',').map(p => p.trim()).filter(p => p).some(p => textContent.toLocaleUpperCase('tr-TR').includes(p)); } 
                else { eslesti = textContent.toLocaleUpperCase('tr-TR').indexOf(filter) > -1; }
            }

            if (baslikEslesti) eslesti = true;
            satirlar[j].style.display = eslesti ? "" : "none";
            if (eslesti) klasorGoster = true;
        }
        
        klasorler[i].style.display = klasorGoster ? "" : "none";
        if (klasorGoster) genelBulundu = true;

        const icerik = klasorler[i].querySelector('.grup-icerik-alani');
        if (icerik) { if (filter !== "" && klasorGoster) { icerik.classList.add('goster'); } else if (filter === "") { icerik.classList.remove('goster'); } }
    }

    if(typeof topluIslemKapat === "function") topluIslemKapat();
    let uyari = document.getElementById(containerId + '_uyari');
    if (!uyari) { uyari = document.createElement('div'); uyari.id = containerId + '_uyari'; uyari.style = 'text-align: center; padding: 30px; color: var(--danger); font-weight: bold; background: rgba(239,68,68,0.1); border: 1px dashed var(--danger); border-radius: 8px; margin-top: 15px;'; container.appendChild(uyari); }
    if (!genelBulundu && filter !== "") { uyari.innerHTML = isOzelFiltre ? '❌ Bekleyen kritik/tehlikeli zafiyet bulunamadı, sistem temiz!' : '❌ Arşivde IP, Etiket veya Port bulunamadı: "' + filter + '"'; uyari.style.display = 'block'; } 
    else { uyari.style.display = 'none'; }
}

function hizliFiltrele(sekme, deger) {
    sekmeAc(null, 'Tab' + sekme);
    if (sekme === 'Arsiv') {
        const aramaKutusu = document.getElementById('aramaArsivAkordeon');
        if (aramaKutusu) {
            if (deger === 'BEKLEYEN_OZELLIKLI') { aramaKutusu.value = ''; } else { aramaKutusu.value = deger; }
            document.getElementById('aramaArsivAkordeon').value = deger === 'BEKLEYEN_OZELLIKLI' ? 'BEKLEYEN_OZELLIKLI' : deger;
            arsivAra('aramaArsivAkordeon', 'arsivAkordeonKonteyner');
            if (deger === 'BEKLEYEN_OZELLIKLI') document.getElementById('aramaArsivAkordeon').value = '';
        }
    }
}

function SLAHesapla() {
    const satirlar = document.querySelectorAll('.tablo-satiri');
    const bugun = new Date();
    satirlar.forEach(satir => {
        const durum = satir.getAttribute('data-durum');
        if (durum && durum.includes('Açık')) {
            const hucreler = satir.querySelectorAll('td');
            if (hucreler.length > 6) {
                const kayitTarihi = new Date(hucreler[1].innerText.trim());
                if (!isNaN(kayitTarihi)) {
                    const farkGun = Math.floor((bugun - kayitTarihi) / (1000 * 60 * 60 * 24));
                    if (farkGun >= 14) { 
                        hucreler[6].innerHTML += `<div style="margin-top:6px;"><span style="background: var(--danger); color: white; padding: 4px 8px; border-radius: 4px; font-size: 10px; font-weight: 900;">🔥 SLA İHLALİ: ${farkGun} GÜN</span></div>`; 
                    } 
                    else if (farkGun >= 7) { 
                        hucreler[6].innerHTML += `<div style="margin-top:6px;"><span style="background: var(--warning); color: black; padding: 4px 8px; border-radius: 4px; font-size: 10px; font-weight: 900;">⚠️ RİSKLİ: ${farkGun} GÜN</span></div>`; 
                    }
                }
            }
        }
    });
}

// Global functions for inline handlers
window.toggleTheme = toggleTheme;
window.sekmeAc = sekmeAc;
window.modalKapat = modalKapat;
window.profilDropdownAc = profilDropdownAc;
window.mobilMenuAc = mobilMenuAc;
window.tabloAra = tabloAra;
window.akordeonAra = akordeonAra;
window.arsivAra = arsivAra;
window.hizliFiltrele = hizliFiltrele;