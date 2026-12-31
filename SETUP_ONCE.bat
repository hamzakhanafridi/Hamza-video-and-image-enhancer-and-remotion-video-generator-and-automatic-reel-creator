@echo off
setlocal
cd /d "%~dp0"
title Hamza Enhancer - ONE TIME SETUP
echo ==================================================
echo   HAMZA ENHANCER - one time setup
echo   (Ye sirf pehli baar chalana hai. Baad mein update
echo    ke liye sirf UPDATE_APP.bat ya app folder replace)
echo ==================================================
echo.
where python >nul 2>nul || (echo Python install nahi hai. python.org se install karein ^(Add to PATH tick karein^) phir dobara chalayein. & pause & exit /b 1)

echo [1/5] Python libraries install ho rahi hain...
python -m pip install --quiet --upgrade pillow pyinstaller customtkinter tkinterdnd2 || goto :err

if not exist engines mkdir engines
if not exist engines\ffmpeg.exe (
  echo [2/5] FFmpeg download ho raha hai ^(~100 MB, sirf ek baar^)...
  powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest 'https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip' -OutFile engines\ff.zip; Expand-Archive engines\ff.zip -DestinationPath engines\ff_tmp -Force; Copy-Item (Get-ChildItem engines\ff_tmp -Recurse -Filter ffmpeg.exe | Select-Object -First 1).FullName engines\ffmpeg.exe; Remove-Item engines\ff.zip,engines\ff_tmp -Recurse -Force"
) else (echo [2/5] ffmpeg pehle se maujood hai - skip.)
if not exist engines\ffmpeg.exe goto :err

if not exist engines\realesrgan\realesrgan-ncnn-vulkan.exe (
  echo [3/5] Real-ESRGAN AI engine download ho raha hai ^(sirf ek baar^)...
  powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest 'https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesrgan-ncnn-vulkan-20220424-windows.zip' -OutFile engines\esr.zip; Expand-Archive engines\esr.zip -DestinationPath engines\realesrgan -Force; Remove-Item engines\esr.zip -Force"
) else (echo [3/5] Real-ESRGAN pehle se maujood hai - skip.)
if not exist engines\realesrgan\realesrgan-ncnn-vulkan.exe goto :err

echo [4/5] Launcher ban raha hai ^(2-4 minute^)...
python -m PyInstaller --noconfirm --clean --windowed --name "Hamza Enhancer" --collect-all customtkinter --collect-all tkinterdnd2 --collect-submodules PIL launcher.py || goto :err

echo [5/5] Software folder tayyar ho raha hai...
if exist "Hamza Enhancer" (
  rem purani settings/engines ko chhua nahi - sirf launcher + app update
  xcopy /e /i /y "dist\Hamza Enhancer\*" "Hamza Enhancer\" >nul
) else (
  move "dist\Hamza Enhancer" "Hamza Enhancer" >nul
)
xcopy /e /i /y app "Hamza Enhancer\app\" >nul
if not exist "Hamza Enhancer\ffmpeg.exe" copy /y engines\ffmpeg.exe "Hamza Enhancer\" >nul
if not exist "Hamza Enhancer\realesrgan\realesrgan-ncnn-vulkan.exe" xcopy /e /i /y engines\realesrgan "Hamza Enhancer\realesrgan\" >nul
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Hamza Enhancer.lnk'); $s.TargetPath='%~dp0Hamza Enhancer\Hamza Enhancer.exe'; $s.WorkingDirectory='%~dp0Hamza Enhancer'; $s.Save()"
echo.
echo ==================================================
echo  TAYYAR!  Desktop par "Hamza Enhancer" shortcut ban gaya.
echo  Software folder: %~dp0Hamza Enhancer
echo.
echo  UPDATE ke liye: naya "app" folder is project folder mein rakhein
echo  aur UPDATE_APP.bat chalayein (1 second). Kuch dobara install nahi hota.
echo ==================================================
pause
exit /b 0
:err
echo.
echo Kuch masla aaya. Upar likha error mujhe bhej dein.
pause
exit /b 1
