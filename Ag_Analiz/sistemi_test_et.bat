@echo off
title TorunNet SOC - Uretim Ortami Test Baslaticisi
color 0F

echo ========================================================
echo        TORUNNET SOC - SISTEM TEST ARACI
echo ========================================================
echo.
echo Bu arac sadece kurulum veya sorun giderme (IT) amaciyla 
echo uretilmistir. Arka planda degil, GORUNUR modda calisir.
echo Eger sistem cokerse ekran KAPANMAZ ve hatayi gosterir.
echo.

:: 1. Dinamik Dizin Bulma
cd /d "%~dp0"
echo [*] Calisma dizini: %CD%

:: 2. Eski gorevleri temizle (SADECE 8081 Portunu isgal eden surec)
echo [*] Sadece bu projeye ait eski Python gorevleri temizleniyor...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8081') do (
    taskkill /F /PID %%a >nul 2>&1
)

echo [*] Portlarin bosa dusmesi icin bekleniyor...
timeout /t 2 >nul

:: 3. Baslatma Denemesi (pythonw.exe YERINE python.exe kullanilir ki hatalar ekrana dussun)
echo [*] Sistem baslatiliyor (venv\Scripts\python.exe run.py)...
echo ========================================================
echo.

"venv\Scripts\python.exe" run.py

echo.
echo ========================================================
color 4F
echo [UYARI] UYGULAMA COKTU VEYA KAPATILDI!
echo Lutfen yukaridaki hata mesajlarini (Traceback) inceleyin.
echo Eger "Address already in use" veya "[WinError 10048]" hatasi 
echo goruyorsaniz 8081 portu baska bir uygulama tarafindan kullaniliyordur.
echo ========================================================
pause
