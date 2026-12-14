@echo off
cd /d "%~dp0"
chcp 65001 >nul
echo [1/3] Подготовка Python
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || goto fail
)
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys; assert sys.version_info >= (3,11)" || goto fail
if not exist .venv\ready (
  "%PY%" -m pip install -r requirements.txt || goto fail
  echo ok>.venv\ready
)
echo [2/3] Подготовка базы
"%PY%" -m scripts.init_db || goto fail
echo [3/3] http://127.0.0.1:8000/   Ctrl+C для остановки
"%PY%" -m scripts.launch
if errorlevel 1 goto fail
exit /b
:fail
echo Ошибка запуска. Проверьте Python 3.11+, интернет при первой установке и свободный порт 8000.
pause
exit /b 1
