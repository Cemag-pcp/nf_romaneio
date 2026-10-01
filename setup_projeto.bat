@echo off
setlocal

cd /d "%~dp0"

echo ==========================================
echo  Setup do projeto NF_romaneio
echo ==========================================

set "PYTHON_CMD="

where py >nul 2>&1
if %errorlevel%==0 (
    set "PYTHON_CMD=py -3"
) else (
    where python >nul 2>&1
    if %errorlevel%==0 (
        set "PYTHON_CMD=python"
    )
)

if not defined PYTHON_CMD (
    echo [ERRO] Python nao encontrado no PATH.
    echo Instale o Python 3 e rode este script novamente.
    pause
    exit /b 1
)

where git >nul 2>&1
if errorlevel 1 (
    echo [ERRO] Git nao encontrado no PATH.
    pause
    exit /b 1
)

if not exist "requirements.txt" (
    echo [ERRO] Arquivo requirements.txt nao encontrado na pasta do projeto.
    pause
    exit /b 1
)

echo [1/5] Atualizando o repositorio...
git pull
if errorlevel 1 (
    echo [ERRO] git pull falhou.
    pause
    exit /b 1
)

echo [2/5] Criando ambiente virtual...
if not exist ".venv\Scripts\activate.bat" (
    call %PYTHON_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERRO] Falha ao criar o ambiente virtual.
        pause
        exit /b 1
    )
) else (
    echo Ambiente virtual .venv ja existe.
)

echo [3/5] Ativando ambiente virtual...
call ".venv\Scripts\activate.bat"
if errorlevel 1 (
    echo [ERRO] Falha ao ativar o ambiente virtual.
    pause
    exit /b 1
)

echo [4/5] Instalando dependencias do requirements.txt...
python -m pip install --upgrade pip >nul
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [ERRO] Falha ao instalar as dependencias.
    pause
    exit /b 1
)

echo [5/5] Verificando configuracao...
if not exist ".env" (
    echo.
    echo [ERRO] Arquivo .env nao encontrado.
    echo Copie ".env.example" para ".env" e preencha as credenciais antes de continuar.
    pause
    exit /b 1
)

echo.
echo Setup concluido. Abrindo o programa...
python interface.py

endlocal
pause
