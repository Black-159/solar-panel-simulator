# Sets up what is missing, builds the UI if its sources changed, and starts the app.
# Usage: powershell -ExecutionPolicy Bypass -File start.ps1 [-Port 8000] [-NoBrowser]
param([int]$Port = 8000, [switch]$NoBrowser)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
$frontend = Join-Path $root "frontend"
$index = Join-Path $frontend "dist\index.html"

function Assert-LastExit([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed (exit code $LASTEXITCODE)" }
}

foreach ($tool in "python", "npm") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool was not found. Install Python 3.13+ and Node.js 24+, then run this again."
    }
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Close the other program or pass -Port with another number."
}

if (-not (Test-Path $python)) {
    Write-Host "Creating backend\.venv ..."
    python -m venv (Join-Path $root "backend\.venv")
    Assert-LastExit "Creating the virtual environment"
}
& $python -c "import fastapi, numpy, pydantic, scipy, uvicorn"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Installing Python packages into backend\.venv ..."
    & $python -m pip install --disable-pip-version-check -q -r (Join-Path $root "backend\requirements.txt")
    Assert-LastExit "Installing Python packages"
}

Push-Location $frontend
try {
    if (-not (Test-Path "node_modules")) {
        Write-Host "Installing frontend packages ..."
        npm.cmd ci --no-fund --no-audit
        Assert-LastExit "npm ci"
    }
    $sources = @(Get-ChildItem src -Recurse -File) + @(Get-Item index.html, package-lock.json, vite.config.ts)
    $newest = ($sources | Measure-Object LastWriteTime -Maximum).Maximum
    if (-not (Test-Path $index) -or (Get-Item $index).LastWriteTime -lt $newest) {
        Write-Host "Building the frontend ..."
        npm.cmd run build
        Assert-LastExit "Frontend build"
    }
} finally { Pop-Location }

$url = "http://127.0.0.1:$Port"
Write-Host "Simulator: $url   (Ctrl+C stops it)"
if (-not $NoBrowser) {
    # Opens the page only once the server answers.
    Start-Job -ArgumentList $url {
        param($url)
        foreach ($i in 1..60) {
            try { Invoke-WebRequest "$url/api/health" -UseBasicParsing | Out-Null; Start-Process $url; break }
            catch { Start-Sleep -Milliseconds 500 }
        }
    } | Out-Null
}
& $python -m uvicorn api.main:app --app-dir (Join-Path $root "backend") --host 127.0.0.1 --port $Port
