@echo off
if "%~1"=="gizli_mod" goto :baslat_gercek

set "vbs_file=%temp%\torunnet_gizli_%random%.vbs"
echo Set WshShell = CreateObject("WScript.Shell") > "%vbs_file%"
echo WshShell.Run chr(34) ^& "%~f0" ^& chr(34) ^& " gizli_mod", 0, False >> "%vbs_file%"
cscript //nologo "%vbs_file%"
del "%vbs_file%"
exit /b

:baslat_gercek
:: ÖNEMLİ: Scriptin olduğu klasöre odaklan
cd /d "%~dp0"

:: Portu temizle
for /f "tokens=5" %%a in ('netstat -ano ^| findstr :8081') do (
    taskkill /F /PID %%a >nul 2>&1
)
timeout /t 2 >nul

:: venv kontrolü (Hata almamak için)
if not exist "venv\Scripts\pythonw.exe" (
    echo [HATA] venv klasörü eksik! >> sistem_hatasi.log
    exit /b
)

:: Başlat ve Logla
start "" /B "venv\Scripts\pythonw.exe" run.py >> "sistem_hatasi.log" 2>&1
exit /b