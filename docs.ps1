# SoftForge - Inicializador da Documentacao Offline
param(
    [switch]$BuildOnly
)
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$DocsDir = Join-Path $ScriptDir "docs"

Write-Host "======================================================" -ForegroundColor Cyan
Write-Host "   SoftForge - Servidor de Documentacao Offline (HTML)" -ForegroundColor Cyan
Write-Host "======================================================" -ForegroundColor Cyan
Write-Host ""

Set-Location $DocsDir
$env:VITEPRESS_OUT_DIR = "./.vitepress/preview-dist"

if (-not (Test-Path "node_modules")) {
    Write-Host "[*] Instalando dependencias do VitePress..." -ForegroundColor Yellow
    npm.cmd install
}

Write-Host "[*] Gerando arquivos HTML de preview em docs\.vitepress\preview-dist..." -ForegroundColor Yellow
npx.cmd vitepress build

if ($BuildOnly) {
    Write-Host "[OK] Build de preview da documentacao concluido!" -ForegroundColor Green
    exit 0
}

Write-Host "[*] Abrindo documentacao em: http://localhost:5174" -ForegroundColor Green
Start-Process "http://localhost:5174"

Write-Host "[*] Servindo arquivos HTML estaticos de preview..." -ForegroundColor Green
npx.cmd vitepress preview --port 5174
