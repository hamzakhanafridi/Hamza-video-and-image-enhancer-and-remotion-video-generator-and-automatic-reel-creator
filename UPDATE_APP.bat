@echo off
cd /d "%~dp0"
if not exist "Hamza Enhancer\app" (echo Pehle SETUP_ONCE.bat chalayein. & pause & exit /b 1)
xcopy /e /i /y app "Hamza Enhancer\app\" >nul
echo Update ho gaya! Ab "Hamza Enhancer" software dobara kholein.
pause
