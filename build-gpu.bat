@echo off
setlocal
cd /d "%~dp0"
echo.
echo  Stamma - build for NVIDIA graphics cards
echo  =======================================
echo  Builds Stamma with CUDA support and installs it in
echo  %LOCALAPPDATA%\Programs\Stamma GPU, with a Start menu shortcut.
echo  The first build downloads about 3 GB and takes 10-20 minutes.
echo.

where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo No NVIDIA graphics card driver was found. Install the NVIDIA driver first.
  pause
  exit /b 1
)

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install Python 3.10 or newer from
  echo https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist ".venv-gpu\Scripts\python.exe" (
  echo Creating a private Python environment in .venv-gpu ...
  %PY% -m venv .venv-gpu || goto :fail
)
set "VPY=.venv-gpu\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip || goto :fail
echo.
echo Installing PyTorch with CUDA support ...
"%VPY%" -m pip install torch --index-url https://download.pytorch.org/whl/cu128 || goto :fail
"%VPY%" -m pip install -r requirements.txt pyinstaller || goto :fail

echo.
echo Downloading the AI model ...
"%VPY%" tools\fetch_model.py model || goto :fail

echo.
echo Building the app ...
"%VPY%" -m PyInstaller --noconfirm --distpath dist-gpu --workpath build-gpu stamma.spec || goto :fail

echo.
echo Testing the app ...
if exist selftest-gpu.txt del selftest-gpu.txt
start "" /wait "dist-gpu\Stamma\Stamma.exe" --selftest "%CD%\selftest-gpu.txt"
type selftest-gpu.txt
findstr /b "ok" selftest-gpu.txt >nul || goto :fail
findstr "device=cuda" selftest-gpu.txt >nul || echo WARNING: the app did not use the graphics card.

echo.
echo Installing ...
set "DEST=%LOCALAPPDATA%\Programs\Stamma GPU"
robocopy "dist-gpu\Stamma" "%DEST%" /MIR /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :fail
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Programs')+'\Stamma GPU.lnk'); $s.TargetPath='%DEST%\Stamma.exe'; $s.WorkingDirectory='%DEST%'; $s.Description='Stamma for NVIDIA graphics cards'; $s.Save()" || goto :fail

echo.
echo Done. Start "Stamma GPU" from the Start menu.
echo To rebuild after an update, run build-gpu.bat again.
echo To uninstall, delete "%DEST%" and the Start menu shortcut.
echo.
pause
exit /b 0

:fail
echo.
echo The build failed. See the messages above.
pause
exit /b 1
