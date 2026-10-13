# SoftForge — Script de Inicialização Completa do Ambiente de Desenvolvimento
# Inicia:
# 1. Microserviço WhatsApp Gateway (Go / whatsmeow) -> http://localhost:8085
# 2. Backend FastAPI (Python)                       -> http://localhost:8002
# 3. Frontend Vite SPA (React)                      -> http://localhost:5173

$ErrorActionPreference = "Stop"

Write-Host "========================================================" -ForegroundColor Cyan
Write-Host "   SoftForge — Inicializando Ambiente Completo (WhatsApp)" -ForegroundColor Cyan
Write-Host "========================================================" -ForegroundColor Cyan

$rootDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# 1. Iniciar WhatsApp Gateway (Go)
$gatewayExe = Join-Path $rootDir "services\whatsapp-gateway\whatsapp-gateway.exe"
if (Test-Path $gatewayExe) {
    Write-Host "[1/3] Iniciando WhatsApp Gateway (porta 8085)..." -ForegroundColor Yellow
    $gatewayProc = Start-Process -FilePath $gatewayExe -WorkingDirectory (Split-Path $gatewayExe) -PassThru
    Write-Host "  -> Gateway ativo (PID: $($gatewayProc.Id)) em http://localhost:8085" -ForegroundColor Green
} else {
    Write-Host "[!] Executável $gatewayExe não encontrado. Compile com 'go build'." -ForegroundColor Red
}

# 2. Iniciar Backend FastAPI (Python)
$pythonExe = Join-Path $rootDir "apps\api\.venv\Scripts\python.exe"
Write-Host "[2/3] Iniciando Backend FastAPI (porta 8002)..." -ForegroundColor Yellow
$apiProc = Start-Process -FilePath $pythonExe -ArgumentList "-m", "uvicorn", "src.main:app", "--app-dir", "apps/api", "--reload", "--port", "8002" -WorkingDirectory $rootDir -PassThru
Write-Host "  -> Backend ativo (PID: $($apiProc.Id)) em http://localhost:8002" -ForegroundColor Green

# 3. Iniciar Frontend Vite (React)
Write-Host "[3/3] Iniciando Frontend Vite (porta 5173)..." -ForegroundColor Yellow
$webDir = Join-Path $rootDir "apps\web"
$viteProc = Start-Process -FilePath "npm.cmd" -ArgumentList "run", "dev" -WorkingDirectory $webDir -PassThru
Write-Host "  -> Frontend ativo (PID: $($viteProc.Id)) em http://localhost:5173" -ForegroundColor Green

Write-Host "`n========================================================" -ForegroundColor Green
Write-Host "  TUDO PRONTO! ACESSE O SOFTFORGE EM:" -ForegroundColor Green
Write-Host "  URL: http://localhost:5173" -ForegroundColor White
Write-Host "========================================================" -ForegroundColor Green
Write-Host "Pressione qualquer tecla ou Ctrl+C para encerrar todos os processos..." -ForegroundColor Gray

try {
    [Console]::ReadKey($true) | Out-Null
} finally {
    Write-Host "`nEncerrando processos..." -ForegroundColor Yellow
    if ($gatewayProc -and -not $gatewayProc.HasExited) { Stop-Process -Id $gatewayProc.Id -Force -ErrorAction SilentlyContinue }
    if ($apiProc -and -not $apiProc.HasExited) { Stop-Process -Id $apiProc.Id -Force -ErrorAction SilentlyContinue }
    if ($viteProc -and -not $viteProc.HasExited) { Stop-Process -Id $viteProc.Id -Force -ErrorAction SilentlyContinue }
    Write-Host "Ambiente finalizado com sucesso." -ForegroundColor Green
}
