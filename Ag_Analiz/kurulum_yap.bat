@echo off
title TorunNet SOC - Otomatik Kurulum
color 0A

echo ========================================================
echo         TORUNNET SOC - OTOMATIK KURULUM ARACI
echo ========================================================
echo.
echo Bu arac projeyi bu bilgisayara tek tikla kurar.
echo Gereksiz kod/komut yazmaniza gerek kalmaz.
echo.
pause

cd /d "%~dp0"

echo.
echo [*] Sanal ortam (venv) olusturuluyor... (Lutfen bekleyin)
python -m venv venv

echo.
echo [*] Gerekli kutuphaneler (Flask, Waitress vb.) yukleniyor...
venv\Scripts\python.exe -m pip install --upgrade pip --trusted-host pypi.org --trusted-host files.pythonhosted.org --trusted-host pypi.python.org
venv\Scripts\pip.exe install -r requirements.txt --trusted-host pypi.org --trusted-host files.pythonhosted.org --trusted-host pypi.python.org

if not exist ".env" (
    echo.
    echo [*] .env dosyasi olusturuluyor...
    copy .env.example .env >nul
)

echo.
echo ========================================================
echo [OK] KURULUM TAMAMLANDI!
echo ========================================================
echo.
echo Siradaki Adim:
echo 1. '.env' dosyasini Not Defteri ile acip icindeki sifre/key bilgilerini doldurun.
echo 2. Kurulumu test etmek icin 'sistemi_test_et.bat' dosyasina tiklayin.
echo.
pause