@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    python -m venv venv
    if errorlevel 1 goto failed
)

venv\Scripts\python.exe -m pip install -r requirements.txt -q
if errorlevel 1 goto failed

if not exist "dist\index.html" (
    where npm.cmd >nul 2>&1
    if errorlevel 1 (
        echo 请安装 Node.js，然后重新运行。本服务需要构建网页工作台。
        goto failed
    )
    if not exist "frontend\node_modules" (
        call npm.cmd --prefix frontend ci
        if errorlevel 1 goto failed
    )
    call npm.cmd --prefix frontend run build
    if errorlevel 1 goto failed
)

venv\Scripts\python.exe ocs_ai_answerer_advanced.py
if errorlevel 1 goto failed
exit /b 0

:failed
echo 启动失败，请检查上方的错误信息。
pause
exit /b 1
