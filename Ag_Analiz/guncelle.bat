@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

:: ═══════════════════════════════════════════════════════════════════
::  TorunNet SOC — Profesyonel Güncelleme Scripti
::  Gereksinim: Robocopy (Windows Vista+), taskkill
:: ═══════════════════════════════════════════════════════════════════

:: ── Yapılandırma ────────────────────────────────────────────────────
set "PROD_DIR=C:\TorunNet"
set "SOURCE_DIR=C:\TorunNet_Kaynak"
set "BACKUP_DIR=C:\TorunNet_Yedek"
set "PORT=8081"
set "PYTHON=C:\TorunNet\venv\Scripts\python.exe"
set "LOG=%PROD_DIR%\logs\guncelleme.log"

:: Timestamp (YYYYMMDD_HHMMSS)
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /format:value') do set DT=%%I
set "STAMP=%DT:~0,8%_%DT:~8,6%"

:: ── Renk yardımcıları ───────────────────────────────────────────────
set "YESIL=[92m"
set "KIRMIZI=[91m"
set "SARI=[93m"
set "RESET=[0m"
set "BOLD=[1m"

echo.
echo %BOLD%═══════════════════════════════════════════════════%RESET%
echo %BOLD%  TorunNet SOC ^| Güncelleme Sistemi%RESET%
echo %BOLD%  Tarih: %DATE% %TIME:~0,8%%RESET%
echo %BOLD%═══════════════════════════════════════════════════%RESET%
echo.

:: ── 1) ADIM: Sistemi Güvenli Durdur ─────────────────────────────────
echo %SARI%[1/5] Sistem durduruluyor (Port %PORT%)...%RESET%
echo [%DATE% %TIME%] GUNCELLEME BASLADI >> "%LOG%"

:: Port üzerinden çalışan Python sürecini bul ve durdur
for /f "tokens=5" %%P in ('netstat -aon ^| findstr ":%PORT% " ^| findstr "LISTENING"') do (
    set "PID=%%P"
)

if defined PID (
    taskkill /PID %PID% /F >nul 2>&1
    echo %YESIL%  [OK] PID %PID% durduruldu.%RESET%
    echo [%DATE% %TIME%] PID %PID% durduruldu. >> "%LOG%"
    timeout /t 3 /nobreak >nul
) else (
    echo %SARI%  [!] Calisir proses bulunamadi, devam ediliyor.%RESET%
)

:: ── 2) ADIM: Veritabanı Yedeği ───────────────────────────────────────
echo.
echo %SARI%[2/5] Veritabani yedekleniyor...%RESET%

if not exist "%BACKUP_DIR%" mkdir "%BACKUP_DIR%"

:: DB adını config'den oku, yoksa varsayılan
set "DB_FILE=%PROD_DIR%\AgAnaliz_Pro.db"
if exist "%DB_FILE%" (
    copy /Y "%DB_FILE%" "%BACKUP_DIR%\AgAnaliz_Pro_%STAMP%.db" >nul
    echo %YESIL%  [OK] Yedek olusturuldu: AgAnaliz_Pro_%STAMP%.db%RESET%
    echo [%DATE% %TIME%] DB yedeklendi: AgAnaliz_Pro_%STAMP%.db >> "%LOG%"
) else (
    echo %SARI%  [!] Veritabani dosyasi bulunamadi, atlaniyor.%RESET%
)

:: .env yedeği
if exist "%PROD_DIR%\.env" (
    copy /Y "%PROD_DIR%\.env" "%BACKUP_DIR%\.env_%STAMP%.bak" >nul
    echo %YESIL%  [OK] .env yedeklendi.%RESET%
)

:: ── 3) ADIM: Dosyaları Kopyala (Robocopy) ────────────────────────────
echo.
echo %SARI%[3/5] Dosyalar kopyalaniyor (sadece degisiklikler)...%RESET%

if not exist "%SOURCE_DIR%" (
    echo %KIRMIZI%  [HATA] Kaynak dizin bulunamadi: %SOURCE_DIR%%RESET%
    echo [%DATE% %TIME%] HATA: Kaynak dizin yok: %SOURCE_DIR% >> "%LOG%"
    goto :BASARISIZ
)

:: Robocopy: sadece yeni/değişen dosyaları kopyala
:: /MIR kullanmıyoruz — silme işlemi yapmasın
:: /XF = exclude files, /XD = exclude directories
robocopy "%SOURCE_DIR%" "%PROD_DIR%" /E /IS /IT /DCOPY:DAT ^
    /XF .env *.db *.log *.bak ^
    /XD venv instance __pycache__ ".git" ^
    /LOG+:"%LOG%" /NP /NDL /NFL ^
    /R:2 /W:3

set "RC=%ERRORLEVEL%"
:: Robocopy: 0=değişiklik yok, 1=kopyalandı, 2-7=uyarı, 8+=hata
if %RC% GEQ 8 (
    echo %KIRMIZI%  [HATA] Robocopy basarisiz oldu. Kod: %RC%%RESET%
    echo [%DATE% %TIME%] HATA: Robocopy kodu %RC% >> "%LOG%"
    goto :BASARISIZ
)

echo %YESIL%  [OK] Dosyalar kopyalandi. Robocopy kodu: %RC%%RESET%

:: ── 4) ADIM: Bağımlılık Güncelleme ──────────────────────────────────
echo.
echo %SARI%[4/5] Python bagimliliklar kontrol ediliyor...%RESET%

if exist "%PROD_DIR%\requirements.txt" (
    "%PYTHON%" -m pip install -r "%PROD_DIR%\requirements.txt" --quiet --no-warn-script-location
    echo %YESIL%  [OK] Bagimliliklar guncellendi.%RESET%
    echo [%DATE% %TIME%] pip install tamamlandi. >> "%LOG%"
) else (
    echo %SARI%  [!] requirements.txt bulunamadi, atlaniyor.%RESET%
)

:: ── 5) ADIM: Sistemi Yeniden Başlat ──────────────────────────────────
echo.
echo %SARI%[5/5] Sistem yeniden baslatiliyor...%RESET%

start "TorunNet SOC" /D "%PROD_DIR%" "%PYTHON%" run.py

timeout /t 5 /nobreak >nul

:: Port kontrolü
netstat -aon | findstr ":%PORT% " | findstr "LISTENING" >nul 2>&1
if %ERRORLEVEL%==0 (
    echo.
    echo %YESIL%%BOLD%═══════════════════════════════════════════════════%RESET%
    echo %YESIL%%BOLD%  [BASARILI] Sistem %PORT% portunda aktif!%RESET%
    echo %YESIL%%BOLD%  http://127.0.0.1:%PORT%%RESET%
    echo %YESIL%%BOLD%═══════════════════════════════════════════════════%RESET%
    echo [%DATE% %TIME%] GUNCELLEME TAMAMLANDI — Port %PORT% aktif. >> "%LOG%"
) else (
    echo %SARI%  [!] Port %PORT% henuz aktif degil. Loglar kontrol edilsin.%RESET%
    echo %SARI%  Log: %PROD_DIR%\logs\torunnet.log%RESET%
    echo [%DATE% %TIME%] UYARI: Sistem baslatildi fakat port %PORT% aktif degil. >> "%LOG%"
)

echo.
pause
exit /b 0

:BASARISIZ
echo.
echo %KIRMIZI%%BOLD%  [KRITIK] Guncelleme basarisiz! Sistem eski versiyonda calismaya devam ediyor.%RESET%
echo %KIRMIZI%  Log: %LOG%%RESET%
echo [%DATE% %TIME%] GUNCELLEME BASARISIZ. >> "%LOG%"

:: Eski sistemi yeniden başlat (rollback)
echo %SARI%  Sistem eski versiyonla yeniden baslatiliyor...%RESET%
start "TorunNet SOC" /D "%PROD_DIR%" "%PYTHON%" run.py
echo.
pause
exit /b 1