@echo off
setlocal
cd /d "%~dp0"
echo.
echo  Stamma setup
echo  ============
echo.

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install Python 3.10 or newer from
  echo https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating a private Python environment in .venv ...
  %PY% -m venv .venv || goto :fail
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

echo.
echo Done. Start the app with Stamma.bat
echo.
pause
exit /b 0

:fail
echo.
echo Setup failed. See the messages above.
pause
exit /b 1
