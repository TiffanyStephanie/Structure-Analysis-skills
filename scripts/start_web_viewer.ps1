param(
    [int]$Port = 5173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Viewer = Join-Path $Root "web-viewer"

if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js was not found on PATH. Install Node.js 20 or newer."
}

if (-not (Get-Command pnpm -ErrorAction SilentlyContinue)) {
    Write-Error "pnpm was not found on PATH. Install pnpm 11.7.0 or enable Corepack."
}

Push-Location $Viewer
try {
    pnpm install --frozen-lockfile
    pnpm run dev -- --host 127.0.0.1 --port $Port
}
finally {
    Pop-Location
}
