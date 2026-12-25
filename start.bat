@echo off
setlocal EnableExtensions
chcp 65001 >nul

rem ============================================================
rem  ECIMS 一键启动脚本（Windows）
rem  双击运行，或在命令行执行 start.bat [serve.py 参数]
rem ============================================================

cd /d "%~dp0"
set "ROOT=%~dp0"
set "PROJECT=%ROOT%ECIMS"

rem ---------- 1. 选择 Python 解释器 ----------
if defined ECIMS_PYTHON (
    set "PY=%ECIMS_PYTHON%"
    goto :have_python
)
if exist "%ROOT%django\Scripts\python.exe" (
    set "PY=%ROOT%django\Scripts\python.exe"
    goto :have_python
)
if exist "%ROOT%venv\Scripts\python.exe" (
    set "PY=%ROOT%venv\Scripts\python.exe"
    goto :have_python
)
if exist "%ROOT%.venv\Scripts\python.exe" (
    set "PY=%ROOT%.venv\Scripts\python.exe"
    goto :have_python
)

echo [ECIMS] 未找到虚拟环境，正在创建 .venv ...
where python >nul 2>nul
if not errorlevel 1 (
    python -m venv "%ROOT%.venv"
    goto :use_new_venv
)
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -m venv "%ROOT%.venv"
    goto :use_new_venv
)
echo [ECIMS] 未找到 Python，请先安装 Python 3.11 或设置 ECIMS_PYTHON。
goto :fail

:use_new_venv
if not exist "%ROOT%.venv\Scripts\python.exe" (
    echo [ECIMS] 创建虚拟环境失败，请检查 Python 安装。
    goto :fail
)
set "PY=%ROOT%.venv\Scripts\python.exe"

:have_python
echo [ECIMS] 使用 Python: %PY%

rem ---------- 2. 检查并安装依赖 ----------
"%PY%" -c "import django, allow_cidr, jinja2, openpyxl, PIL, waitress, hypercorn" >nul 2>nul
if errorlevel 1 (
    echo [ECIMS] 检测到依赖缺失，正在安装 requirements.txt ...
    "%PY%" -m pip install -r "%ROOT%requirements.txt"
    if errorlevel 1 (
        echo [ECIMS] 依赖安装失败，请检查网络或手动安装。
        goto :fail
    )
)

rem ---------- 3. 应用数据库迁移 ----------
cd /d "%PROJECT%"
if errorlevel 1 (
    echo [ECIMS] 无法进入目录：%PROJECT%
    goto :fail
)
if not "%ECIMS_SKIP_MIGRATE%"=="1" (
    echo [ECIMS] 正在应用数据库迁移 ...
    "%PY%" manage.py migrate --noinput
    if errorlevel 1 (
        echo [ECIMS] 数据库迁移失败。
        goto :fail
    )
)

rem ---------- 4. 检查 HTTPS 证书 ----------
set "CERT_ARGS="
if defined ECIMS_CERTFILE goto :cert_ready
if defined ECIMS_KEYFILE goto :cert_ready
if not exist "%PROJECT%\certs\ecims.crt" goto :cert_ready
if not exist "%PROJECT%\certs\ecims.key" goto :cert_ready
set "CERT_ARGS=--certfile certs\ecims.crt --keyfile certs\ecims.key"
echo [ECIMS] 检测到 certs\ecims.crt / certs\ecims.key，将启用 HTTPS。

:cert_ready
rem ---------- 5. 启动服务 ----------
echo [ECIMS] 启动服务（按 Ctrl+C 停止）...
"%PY%" serve.py %CERT_ARGS% %*
set "CODE=%ERRORLEVEL%"
echo [ECIMS] 服务已停止，退出码 %CODE%。
if not "%ECIMS_NO_PAUSE%"=="1" pause
exit /b %CODE%

:fail
echo.
echo [ECIMS] 启动失败，请查看上面的错误信息。
if not "%ECIMS_NO_PAUSE%"=="1" pause
exit /b 1
