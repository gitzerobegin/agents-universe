# deploy-local.ps1 - Start local environment using pre-built images
# Requires: local SQL Server (1433) and Redis (6379) containers running
#
# Usage:
#   .\deploy-local.ps1           # start
#   .\deploy-local.ps1 -Down     # stop
#   .\deploy-local.ps1 -Restart  # restart

param(
    [switch]$Down,
    [switch]$Restart
)

$ErrorActionPreference = "Stop"

if ($Down -or $Restart) {
    Write-Host "Stopping containers..."
    docker compose -f docker-compose.local.yml down
    if (-not $Restart) { exit 0 }
}

# Pull latest images
$Registry = if ($env:REGISTRY) { $env:REGISTRY } else { "driveagent" }
$Tag = if ($env:TAG) { $env:TAG } else { "main" }
Write-Host "Pulling latest images..."
docker pull "${Registry}/driveagent-api:${Tag}"
docker pull "${Registry}/driveagent-web:${Tag}"

# Start
Write-Host ""
Write-Host "Starting containers..."
docker compose -f docker-compose.local.yml up -d
if ($LASTEXITCODE -ne 0) { throw "docker compose failed" }

# Wait for health checks
Write-Host ""
Write-Host "Waiting for services..."
$maxWait = 60
$elapsed = 0
while ($elapsed -lt $maxWait) {
    $apiOk = $false
    $webOk = $false
    try { $apiOk = (Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing).StatusCode -eq 200 } catch {}
    try { $webOk = (Invoke-WebRequest -Uri "http://localhost:8080/heartbeat" -UseBasicParsing).StatusCode -eq 200 } catch {}
    if ($apiOk -and $webOk) { break }
    Start-Sleep 3
    $elapsed += 3
    Write-Host "  API=$apiOk  Web=$webOk  ($elapsed/$maxWait s)"
}

# Result
$apiOk = $false
$webOk = $false
try { $apiOk = (Invoke-WebRequest -Uri "http://localhost:8000/health" -UseBasicParsing).StatusCode -eq 200 } catch {}
try { $webOk = (Invoke-WebRequest -Uri "http://localhost:8080/heartbeat" -UseBasicParsing).StatusCode -eq 200 } catch {}

Write-Host ""
if ($apiOk) { Write-Host "  [OK] API : http://localhost:8000" }
else         { Write-Host "  [FAIL] API : not responding" }
if ($webOk)  { Write-Host "  [OK] Web : http://localhost:8080" }
else         { Write-Host "  [FAIL] Web : not responding" }

if (-not ($apiOk -and $webOk)) {
    Write-Host ""
    Write-Host "Check logs: docker logs driveagent-api-local"
}
