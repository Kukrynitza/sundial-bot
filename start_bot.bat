@echo off
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Не найдено окружение .venv.
    echo Создай его: python -m venv .venv
    echo Потом установи зависимости: .venv\Scripts\python.exe -m pip install -r requirements.txt
    pause
    exit /b 1
)

echo Запускаю Sundial...
".venv\Scripts\python.exe" -m bots.tickets.bot

echo.
echo Бот остановился. Код выхода: %errorlevel%
pause
