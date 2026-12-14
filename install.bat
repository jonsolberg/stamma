@echo off
setlocal
cd /d "%~dp0"
echo.
echo  Stamma setup
echo  ============
echo.

call :findpython
if not defined PY (
  echo Python was not found. Installing Python 3.12 for your user with winget ...
  where winget >nul 2>nul || goto :nopython
  winget install --exact --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
  call :findpython
)
if not defined PY goto :nopython
echo Using Python: %PY%

if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python environment in .venv ...
  "%PY%" -m venv .venv || goto :fail
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip || goto :fail

where nvidia-smi >nul 2>nul
if %errorlevel%==0 (
  echo.
  echo NVIDIA graphics card found - installing PyTorch with CUDA support ...
  "%VPY%" -m pip install torch --index-url https://download.pytorch.org/whl/cu128 || goto :fail
) else (
  echo.
  echo No NVIDIA graphics card found - installing PyTorch for the processor ...
  "%VPY%" -m pip install torch || goto :fail
)

echo.
echo Installing Demucs and audio libraries ...
"%VPY%" -m pip install -r requirements.txt || goto :fail

echo.
echo Downloading the AI model ...
"%VPY%" -c "from demucs.pretrained import get_model; get_model('htdemucs_6s')" || goto :fail
"%VPY%" tools\fetch_chord_model.py model || goto :fail
"%VPY%" tools\fetch_beat_model.py model || goto :fail

echo.
echo Done. Start the app with Stamma.bat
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
echo Setup failed. See the messages above.
pause
exit /b 1
