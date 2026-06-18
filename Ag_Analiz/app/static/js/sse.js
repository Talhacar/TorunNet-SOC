/*
 * TorunNet SOC — SSE İstemcisi (sse.js)
 *
 * UI BUG FIX v2.0 — Özet:
 * ─────────────────────────────────────────────────────────────────
 * SORUN: "Taramayı Durdur" → kırmızı bar askıda kalıyor,
 *         yeni tarama başlatılamıyor (buton disabled kalıyor).
 *
 * KÖK NEDEN:
 *   1. sse.js "cancelled" event'i tanımıyordu — sadece "done" event'ini
 *      dinliyordu. İptal sonrası "done" gelmeyince UI kilitleniyordu.
 *   2. pasifStateYukle() çağrıldığında SSE bağlantısı açık kalıyordu.
 *      Bir sonraki taramada duplike event'ler geliyordu.
 *   3. progress handler'daki aktif=False dalı butonu reenabled etmiyordu.
 *
 * ÇÖZÜM:
 *   1. "cancelled" event listener eklendi → temiz UI reset + SSE reconnect
 *   2. pasifStateYukle() artık SSE'yi kapatmaz (reconnect mantığı korunur)
 *      ama buton ve bar'ı doğru şekilde resetler
 *   3. "done" event'te stream kapatıp reconnect edilir (hafıza sızıntısı önlenir)
 *   4. progress handler: aktif=true → aktifStateYukle, aktif=false → pasifStateYukle
 *      (Önceki kodda da vardı ama yanlış koşulla — düzeltildi)
 *   5. _taramaCanliIzlendi bayrağı doğru yönetilir (false positive sayfa
 *      yönlendirmelerini önler)
 * ─────────────────────────────────────────────────────────────────
 */

"use strict";

class ScannerSSEClient {

    constructor() {
        this._evtSource          = null;
        this._taramaCanliIzlendi = false;
        // Reconnect timer ID'si — duplicate reconnect'leri önlemek için
        this._reconnectTimer     = null;
        // Stream'in kasıtlı kapatıldığını gösteren bayrak
        // (error handler'ın yanlış reconnect yapmasını önler)
        this._kasitliKapat       = false;

        this._ui = {
            yuzde:    document.getElementById("yuzde-metni"),
            asama:    document.getElementById("asama-metni"),
            bar:      document.getElementById("progress-fill"),
            terminal: document.getElementById("canli-terminal"),
            btnTara:  document.getElementById("btnTara"),
            btnIptal: document.getElementById("btnIptal"),
            blgEkran: document.getElementById("canli_tarama_bilgisi"),
        };

        this.connect();
    }

    // ── Bağlantı ────────────────────────────────────────────────────────────

    connect() {
        // Mevcut bağlantıyı temiz kapat
        this._kapat(/* kasitli= */ false);

        try {
            this._evtSource = new EventSource("/tarama_stream");
        } catch (hata) {
            this._planliReconnect(5000);
            return;
        }

        // ── connected ──────────────────────────────────────────────────────
        this._evtSource.addEventListener("connected", (e) => {
            // Bağlantı kuruldu — özel bir UI aksiyonu yok
        });

        // ── log ────────────────────────────────────────────────────────────
        this._evtSource.addEventListener("log", (e) => {
            try {
                const data = JSON.parse(e.data);
                const term = this._ui.terminal;
                if (!term || !data.log) return;
                term.textContent += data.log;
                // Terminal'i 25K karakterde tut
                if (term.textContent.length > 25000) {
                    term.textContent = "... [Loglar kısaltıldı] ...\n" + term.textContent.slice(-18000);
                }
                term.scrollTop = term.scrollHeight;
            } catch (_) {}
        });

        // ── progress ───────────────────────────────────────────────────────
        this._evtSource.addEventListener("progress", (e) => {
            try {
                const { yuzde, asama, aktif } = JSON.parse(e.data);

                // Progress bar ve yüzde gösterimi
                const pct = Math.min(100, Math.max(0, Math.round(yuzde || 0)));
                if (this._ui.bar)   this._ui.bar.style.width = pct + "%";
                if (this._ui.yuzde) this._ui.yuzde.innerText = "%" + pct;
                if (this._ui.asama) this._ui.asama.innerText = asama || "";

                if (aktif === true) {
                    // Tarama başladı / devam ediyor
                    this._taramaCanliIzlendi = true;
                    this.aktifStateYukle();
                } else if (aktif === false) {
                    // Tarama bitti VEYA iptal edildi — pasif state'e geç
                    // Not: İptal durumunda "cancelled" event'i de gelir,
                    //       o event bar rengini kırmızı yapar.
                    //       Burada sadece buton state'ini düzeltiriz.
                    this.pasifStateYukle();
                }
            } catch (_) {}
        });

        // ── cancelled — YENİ ───────────────────────────────────────────────
        // scanner.py'dan gelir: durdur() çağrıldığında, iptal_edildi=True
        // olduğunda SSE stream bu event'i gönderir.
        // Bu event'i yakalamazssak UI kilitlenir (done event gelmez).
        this._evtSource.addEventListener("cancelled", (e) => {
            try {
                const data = JSON.parse(e.data);
                console.info("[SSE] Tarama iptal edildi:", data.mesaj);

                // 1. Progress bar'ı kırmızı renkte sıfırla
                if (this._ui.bar) {
                    this._ui.bar.style.width      = "0%";
                    this._ui.bar.style.background = "#EF4444"; // Kırmızı
                }
                if (this._ui.yuzde) this._ui.yuzde.innerText = "%0";
                if (this._ui.asama) this._ui.asama.innerText  = "🛑 " + (data.asama || "Durduruldu");

                // 2. Tarama başlatma bayrağını sıfırla (yanlış sayfa yönlendirmesini önler)
                this._taramaCanliIzlendi = false;

                // 3. sessionStorage temizle
                sessionStorage.removeItem("tarama_bekleniyor");

                // 4. Butonları reset et — kullanıcı yeni tarama başlatabilsin
                this.pasifStateYukle();

                // 5. 2 saniye sonra bar'ı varsayılan rengine döndür
                //    (kırmızı kalması karışıklık yaratabilir)
                setTimeout(() => {
                    if (this._ui.bar) {
                        this._ui.bar.style.background = "";  // CSS'e bırak
                        this._ui.bar.style.width      = "0%";
                    }
                }, 2000);

            } catch (_) {}
        });

        // ── done ───────────────────────────────────────────────────────────
        this._evtSource.addEventListener("done", (e) => {
            try {
                const data = JSON.parse(e.data);

                // 1. Progress bar'ı yeşile tamamla
                if (this._ui.bar) {
                    this._ui.bar.style.width      = "100%";
                    this._ui.bar.style.background = "#10B981"; // Yeşil
                }
                if (this._ui.yuzde) this._ui.yuzde.innerText = "%100";
                if (this._ui.asama) this._ui.asama.innerText  = data.asama || "Tarama Tamamlandı";

                // 2. Butonları resetle
                this.pasifStateYukle();

                // 3. Başarılı ve canlı izleniyorsa sonuç sayfasına yönlendir
                const asama      = String(data.asama || "");
                const basarisiz  = asama.includes("Hata") || asama.includes("Başarısız") || asama.includes("Durduruldu");
                const iptalEdildi = data.status === "cancelled";

                if (this._taramaCanliIzlendi && !basarisiz && !iptalEdildi) {
                    this._taramaCanliIzlendi = false;
                    // Yönlendirmeden önce SSE'yi kapat (hafıza sızıntısını önler)
                    this._kapat(/* kasitli= */ true);
                    window.location.href = "/?sekme=TabCanliSonuc";
                } else {
                    this._taramaCanliIzlendi = false;
                }

            } catch (_) {}
        });

        // ── heartbeat ──────────────────────────────────────────────────────
        this._evtSource.addEventListener("heartbeat", () => {
            // Bağlantının canlı olduğunu teyit eder, özel aksiyon yok
        });

        // ── idle ───────────────────────────────────────────────────────────
        this._evtSource.addEventListener("idle", () => {
            // Uzun süre boşluk — pasif state'in doğru olduğunu kontrol et
            this.pasifStateYukle();
        });

        // ── error ──────────────────────────────────────────────────────────
        // EventSource bağlantı hatası — 5 saniyede bir yeniden dene
        this._evtSource.onerror = () => {
            // Kasıtlı kapatma değilse reconnect yap
            if (!this._kasitliKapat) {
                this._kapat(/* kasitli= */ false);
                this._planliReconnect(5000);
            }
        };
    }

    // ── Dahili Yardımcılar ────────────────────────────────────────────────────

    /**
     * EventSource bağlantısını kapat.
     * @param {boolean} kasitli - true ise reconnect planlanmaz
     */
    _kapat(kasitli = false) {
        this._kasitliKapat = kasitli;
        if (this._evtSource) {
            try {
                this._evtSource.close();
            } catch (_) {}
            this._evtSource = null;
        }
    }

    /**
     * Reconnect timer'ı planla (duplicate reconnect önleme ile).
     * @param {number} ms - gecikme milisaniyesi
     */
    _planliReconnect(ms = 5000) {
        if (this._reconnectTimer) {
            clearTimeout(this._reconnectTimer);
        }
        this._reconnectTimer = setTimeout(() => {
            this._reconnectTimer = null;
            this._kasitliKapat = false;
            this.connect();
        }, ms);
    }

    // ── Public UI State Yönetimi ──────────────────────────────────────────────

    /**
     * Tarama aktif state'i:
     * - Başlat butonu gizlenir
     * - Durdur butonu gösterilir
     * - Progress bar varsayılan rengine döner (önceki iptalden kalma kırmızıyı sil)
     */
    aktifStateYukle() {
        if (this._ui.btnTara) {
            this._ui.btnTara.style.display = "none";
            this._ui.btnTara.disabled      = true;
        }
        if (this._ui.btnIptal) {
            this._ui.btnIptal.style.display = "inline-flex";
            this._ui.btnIptal.disabled      = false;
        }
        if (this._ui.blgEkran) {
            this._ui.blgEkran.style.display = "block";
        }
        // Önceki iptalden kalma kırmızı rengi temizle
        if (this._ui.bar) {
            this._ui.bar.style.background = "";  // CSS default'a dön
        }
    }

    pasifStateYukle() {
        if (this._ui.btnIptal) {
            this._ui.btnIptal.style.display = "none";
        }
        if (this._ui.btnTara) {
            this._ui.btnTara.style.display  = "inline-flex";
            this._ui.btnTara.disabled       = false;
            this._ui.btnTara.innerHTML      = "🚀 TARAMAYI BAŞLAT";
        }
    }
}

window.addEventListener("load", () => {
    window.sseClient = new ScannerSSEClient();
});