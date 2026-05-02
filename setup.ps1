# ─────────────────────────────────────────────────────────────────────────────
# setup.ps1 — TensorCrew Environment Setup (Windows PowerShell)
# Usage:  .\setup.ps1
# ─────────────────────────────────────────────────────────────────────────────

$ErrorActionPreference = "Stop"

Write-Host "`n📦 Setting up TensorCrew development environment..." -ForegroundColor Cyan

# 1. Environment File
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Host "  ✅ .env file created from .env.example" -ForegroundColor Green
} else {
    Write-Host "  ℹ️  .env file already exists, skipping copy." -ForegroundColor Gray
}

# 2. Dashboard Dependencies
Write-Host "`n🖥️  Installing Dashboard dependencies (Next.js)..." -ForegroundColor Cyan
Push-Location apps/dashboard
npm install
Pop-Location
Write-Host "  ✅ Dashboard dependencies installed." -ForegroundColor Green

# 3. Citizen App Dependencies
Write-Host "`n📱 Installing Citizen App dependencies (Next.js)..." -ForegroundColor Cyan
Push-Location apps/citizen-app
npm install
Pop-Location
Write-Host "  ✅ Citizen app dependencies installed." -ForegroundColor Green

# 4. Python Dependencies
Write-Host "`n🚀 Installing Python API dependencies..." -ForegroundColor Cyan
pip install -r services/api/requirements.txt
Write-Host "  ✅ Python dependencies installed." -ForegroundColor Green

Write-Host "`n🎉 Setup complete! You can now start the project by running:" -ForegroundColor Green
Write-Host "   .\start.ps1`n" -ForegroundColor Yellow
