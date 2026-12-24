@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   Super Ping-Pong Tennis - Edicao Reino Cogumelo
echo ==================================================

set "PY_CMD="
where py >nul 2>&1
if %errorlevel%==0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PY_CMD=python"
    )
)

if "%PY_CMD%"=="" (
    echo [ERRO] Python 3 nao encontrado! Instale em https://www.python.org/downloads/
    pause
    exit /b 1
)

if exist ".venv\Scripts\python.exe" (
    set "PY_RUN=.venv\Scripts\python.exe"
) else (
    %PY_CMD% -c "import pygame, cv2, numpy, mediapipe" >nul 2>&1
    if %errorlevel%==0 (
        set "PY_RUN=%PY_CMD%"
    ) else (
        echo Criando ambiente virtual (.venv) e instalando dependencias na primeira execucao...
        %PY_CMD% -m venv .venv
        if errorlevel 1 (
            echo Falha ao criar .venv, tentando instalar no Python atual...
            %PY_CMD% -m pip install -r requirements.txt
            set "PY_RUN=%PY_CMD%"
        ) else (
            .venv\Scripts\python.exe -m pip install --upgrade pip
            .venv\Scripts\python.exe -m pip install -r requirements.txt
            set "PY_RUN=.venv\Scripts\python.exe"
        )
    )
)

echo Iniciando o jogo...
%PY_RUN% main.py %*
if errorlevel 1 (
    echo.
    echo O jogo encerrou com erro.
    pause
)
