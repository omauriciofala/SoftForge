@echo off
title SoftForge - Documentacao Offline
cd /d "%~dp0docs"
set VITEPRESS_OUT_DIR=./.vitepress/preview-dist

echo ======================================================
echo    SoftForge - Servidor de Documentacao Offline (HTML)
echo ======================================================
echo.

if not exist "node_modules" (
    echo [*] Instalando dependencias do VitePress...
    call npm install
)

echo [*] Gerando arquivos HTML de preview em docs\.vitepress\preview-dist...
call npx vitepress build

echo [*] Abrindo documentacao em: http://localhost:5174
start http://localhost:5174

echo [*] Servindo arquivos HTML estaticos de preview...
call npx vitepress preview --port 5174
pause
