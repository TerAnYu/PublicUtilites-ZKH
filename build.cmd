@echo off
chcp 866 >nul
cd /d "%~dp0"

echo ============================================================
echo  Сборка ЖКХ приложения в EXE
echo ============================================================
echo.
echo  [1] Собрать GUI версию (графический интерфейс)
echo  [2] Собрать CLI версию (командная строка)
echo  [3] Собрать обе версии
echo  [4] Очистить предыдущие сборки
echo  [0] Выход
echo.
set /p choice="Выберите действие (0-4): "

if "%choice%"=="1" (
    echo.
    echo Сборка GUI версии...
    call .venv\Scripts\python.exe build_exe.py
) else if "%choice%"=="2" (
    echo.
    echo Сборка CLI версии...
    call .venv\Scripts\python.exe build_exe.py --cli
) else if "%choice%"=="3" (
    echo.
    echo Сборка обеих версий...
    call .venv\Scripts\python.exe build_exe.py --all
) else if "%choice%"=="4" (
    echo.
    echo Очистка сборок...
    call clean.cmd
) else if "%choice%"=="0" (
    exit /b 0
) else (
    echo Неверный выбор.
)

echo.
pause
