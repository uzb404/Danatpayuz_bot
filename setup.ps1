$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Get-Command py -ErrorAction SilentlyContinue)) { throw 'Python 3.11+ kerak: https://www.python.org/downloads/' }
py -3 -c "import sys; assert sys.version_info >= (3,11)"
if (-not (Test-Path '.venv')) { py -3 -m venv .venv }
& .\.venv\Scripts\python.exe -m pip install --upgrade pip
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path '.env')) { Copy-Item '.env.example' '.env' }
Write-Host 'O‘rnatildi. .env faylini to‘ldiring, so‘ng .\start.ps1 ni bajaring.' -ForegroundColor Green
