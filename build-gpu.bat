@echo off
setlocal
cd /d "%~dp0"
echo.
echo  Stamma - build for NVIDIA graphics cards
echo  =======================================
echo  Builds Stamma with CUDA support and installs it in
echo  %LOCALAPPDATA%\Programs\Stamma GPU, with a Start menu shortcut.
echo  The first build downloads about 3 GB and takes 10-20 minutes.
echo  The model that finds the song's parts (2.7 GB) is downloaded the first time it's used.
echo.

where nvidia-smi >nul 2>nul
if errorlevel 1 (
  echo No NVIDIA graphics card driver was found. Install the NVIDIA driver first.
  pause
  exit /b 1
)

call :findpython
if not defined PY (
  echo Python was not found. Installing Python 3.12 for your user with winget ...
  where winget >nul 2>nul || goto :nopython
  winget install --exact --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  call :findpython
)
if not defined PY goto :nopython
echo Using Python: %PY%

if not exist ".venv-gpu\Scripts\python.exe" (
  echo Creating a private Python environment in .venv-gpu ...
  "%PY%" -m venv .venv-gpu || goto :fail
)
set "VPY=.venv-gpu\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip || goto :fail
echo.
echo Installing PyTorch with CUDA support ...
"%VPY%" -m pip install torch torchaudio torchvision --index-url https://download.pytorch.org/whl/cu128 || goto :fail
"%VPY%" -m pip install -r requirements.txt -r requirements-gpu.txt pyinstaller || goto :fail

echo.
echo Downloading the AI model ...
"%VPY%" tools\fetch_model.py model || goto :fail
"%VPY%" tools\fetch_chord_model.py model || goto :fail
"%VPY%" tools\fetch_beat_model.py model || goto :fail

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
tasklist /fi "imagename eq Stamma.exe" | find /i "Stamma.exe" >nul && (
  echo Stamma is open. Close it, then press a key to continue.
  pause >nul
)
robocopy "dist-gpu\Stamma" "%DEST%" /MIR /R:5 /W:3 /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :fail
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Programs')+'\Stamma GPU.lnk'); $s.TargetPath='%DEST%\Stamma.exe'; $s.WorkingDirectory='%DEST%'; $s.Description='Stamma for NVIDIA graphics cards'; $s.Save()" || goto :fail

echo.
echo Done. Start "Stamma GPU" from the Start menu.
echo To rebuild after an update, run build-gpu.bat again.
echo To uninstall, delete "%DEST%" and the Start menu shortcut.
echo.
pause
exit /b 0

:findpython
rem A real Python - not the Microsoft Store shortcut, which only opens the Store
set "PY="
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python313\python.exe" "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%ProgramFiles%\Python313\python.exe" "%ProgramFiles%\Python312\python.exe") do (
  if not defined PY if exist "%%~P" set "PY=%%~P"
)
if not defined PY for /f "delims=" %%P in ('where python 2^>nul ^| findstr /v /i "WindowsApps"') do (
  if not defined PY set "PY=%%P"
)
exit /b 0

:nopython
echo.
echo Python could not be installed automatically. Install Python 3.12 from
echo https://www.python.org/downloads/ - tick "Add python.exe to PATH" - and run this again.
pause
exit /b 1

:fail
echo.
echo The build failed. See the messages above.
pause
exit /b 1
