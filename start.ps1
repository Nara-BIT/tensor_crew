# -----------------------------------------------------------------------------
# start.ps1 - TensorCrew Full Stack Launcher (Windows PowerShell)
# Usage:  .\start.ps1
# -----------------------------------------------------------------------------

$ErrorActionPreference = "Stop"

Write-Host "`n  TensorCrew - Urban Digital Twin" -ForegroundColor Magenta
Write-Host "  Full Stack Development Server`n" -ForegroundColor Magenta

# -- 1. Environment -----------------------------------------------------------
if (-not (Test-Path .env)) {
    Write-Host "[setup] .env not found - copying from .env.example" -ForegroundColor Yellow
    Copy-Item .env.example .env
}

# -- 2. Infrastructure -------------------------------------------------------
Write-Host "[infra] Starting Docker infrastructure containers..." -ForegroundColor Blue
docker compose -f infra/docker-compose.yml up -d postgres redis zookeeper kafka neo4j kafka-ui redis-commander

Write-Host "[infra] Waiting for services to become healthy..." -ForegroundColor Blue
Start-Sleep -Seconds 12

# -- 3. Backend ----------------------------------------------------------------
Write-Host "[api] Starting FastAPI backend on http://localhost:8000" -ForegroundColor Green
$backendJob = Start-Job -ScriptBlock {
    $env:PYTHONPATH = ".."
    cd services/api
    uvicorn main:app --reload --host 0.0.0.0 --port 8000
}

# -- 4. Dashboard -------------------------------------------------------------
Write-Host "[dashboard] Starting Next.js dashboard on http://localhost:3000" -ForegroundColor Cyan
$dashboardJob = Start-Job -ScriptBlock {
    cd apps/dashboard
    npm run dev
}

# -- 5. Citizen App -----------------------------------------------------------
Write-Host "[citizen] Starting citizen PWA on http://localhost:3001" -ForegroundColor Magenta
$citizenJob = Start-Job -ScriptBlock {
    cd apps/citizen-app
    npm run dev -- --port 3001
}

Start-Sleep -Seconds 5

Write-Host ("`n" + ("=" * 60)) -ForegroundColor Gray
Write-Host "  All services running!" -ForegroundColor Green
Write-Host "`n  FastAPI Backend        -> http://localhost:8000"
Write-Host "  Swagger Docs           -> http://localhost:8000/docs"
Write-Host "  System Health          -> http://localhost:8000/health"
Write-Host "  Dashboard              -> http://localhost:3000"
Write-Host "  Citizen App            -> http://localhost:3001"
Write-Host "  Neo4j Browser          -> http://localhost:7474"
Write-Host "  Kafka UI               -> http://localhost:8080"
Write-Host "  Redis Commander        -> http://localhost:8081"
Write-Host ("`n" + ("=" * 60)) -ForegroundColor Gray
Write-Host "  Press Ctrl+C to stop all services (Job cleanup might require manual 'Stop-Job' if interrupted).`n"

# Keep the main process alive to monitor jobs
try {
    while ($true) {
        Start-Sleep -Seconds 1
    }
}
finally {
    Write-Host "`n[stop] Shutting down all services..." -ForegroundColor Red
    Stop-Job $backendJob, $dashboardJob, $citizenJob
    Remove-Job $backendJob, $dashboardJob, $citizenJob
    docker compose -f infra/docker-compose.yml down
    Write-Host "[stop] All services stopped. Goodbye!" -ForegroundColor Green
}
