param([switch]$QuickTunnel)

$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (-not (Test-Path '.env')) { throw '.env yo‘q. Avval .\setup.ps1' }
$env:PYTHONPATH=$PSScriptRoot
$py=Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) { throw '.venv topilmadi. Avval .\setup.ps1 ni bajaring.' }
if ($QuickTunnel) {
    & $py -c 'from app.bot import validate_settings; validate_settings(require_public_url=False)'
} else {
    & $py -c 'from app.bot import validate_settings; validate_settings()'
}
if ($LASTEXITCODE -ne 0) { throw 'Sozlamalarni tuzatib, .\start.ps1 ni qayta ishga tushiring.' }

$server = Start-Process -FilePath $py `
    -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000' `
    -WorkingDirectory $PSScriptRoot -PassThru
$tunnel = $null
$previousPublicUrl = $env:BOT_PUBLIC_URL
try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        if ($server.HasExited) { throw 'Web server ishga tushmadi.' }
        try {
            Invoke-RestMethod -Uri 'http://127.0.0.1:8000/health' -TimeoutSec 2 | Out-Null
            $ready = $true
            break
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $ready) { throw 'Web server 20 soniyada tayyor bo‘lmadi.' }
    Write-Host 'Backend ishga tushdi: http://127.0.0.1:8000' -ForegroundColor Green
    if ($QuickTunnel) {
        $cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue
        if (-not $cloudflared -or $cloudflared.CommandType -ne 'Application') {
            throw 'Quick Tunnel uchun cloudflared o‘rnating yoki doimiy HTTPS URL sozlang.'
        }
        $runId = [guid]::NewGuid().ToString('N')
        $stdout = Join-Path $PSScriptRoot "cloudflared-start-$runId.out.log"
        $stderr = Join-Path $PSScriptRoot "cloudflared-start-$runId.err.log"
        $tunnel = Start-Process -FilePath $cloudflared.Source `
            -ArgumentList 'tunnel','--url','http://127.0.0.1:8000','--no-autoupdate' `
            -WorkingDirectory $PSScriptRoot -PassThru `
            -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        $publicUrl = $null
        for ($attempt = 0; $attempt -lt 30; $attempt++) {
            if ($tunnel.HasExited) { throw 'Cloudflare Tunnel ishga tushmadi; loglarni tekshiring.' }
            $logText = ''
            if (Test-Path $stdout) { $logText += Get-Content $stdout -Raw -ErrorAction SilentlyContinue }
            if (Test-Path $stderr) { $logText += Get-Content $stderr -Raw -ErrorAction SilentlyContinue }
            $match = [regex]::Match($logText, '(?i)https://[a-z0-9-]+\.trycloudflare\.com')
            if ($match.Success) {
                $publicUrl = $match.Value
                break
            }
            Start-Sleep -Seconds 1
        }
        if (-not $publicUrl) { throw 'Cloudflare HTTPS URL topilmadi; cloudflared loglarini tekshiring.' }
        $healthUrl = "$publicUrl/health"
        $tunnelReady = $false
        for ($attempt = 0; $attempt -lt 15; $attempt++) {
            if ($tunnel.HasExited) { throw 'Cloudflare Tunnel health-check vaqtida to‘xtadi; cloudflared loglarini tekshiring.' }
            try {
                $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 2 -ErrorAction Stop
                if ($health.ok -eq $true) {
                    $tunnelReady = $true
                    break
                }
            } catch {
                Start-Sleep -Seconds 1
            }
        }
        if (-not $tunnelReady) {
            throw 'Quick Tunnel manzili HTTPS orqali backendga ulanmayapti. Tunnelni qayta ishga tushiring yoki doimiy HTTPS domen ishlating.'
        }
        $env:BOT_PUBLIC_URL = $publicUrl
        Write-Host "Vaqtinchalik Mini App URL (terminalni ochiq qoldiring): $publicUrl" -ForegroundColor Green
        & $py -c 'from app.bot import validate_settings; validate_settings()'
        if ($LASTEXITCODE -ne 0) { throw 'Bot sozlamalari noto‘g‘ri.' }
        Write-Host 'Telegramda eski tugma/xabar o‘rniga botga /start yuborib yangi Mini App havolasini oching.' -ForegroundColor Yellow
    }
    Write-Host 'Botni to‘xtatish uchun Ctrl+C bosing.' -ForegroundColor Yellow
    & $py -m app.bot
} finally {
    if ($QuickTunnel) {
        if ($null -eq $previousPublicUrl) {
            Remove-Item Env:BOT_PUBLIC_URL -ErrorAction SilentlyContinue
        } else {
            $env:BOT_PUBLIC_URL = $previousPublicUrl
        }
    }
    if ($tunnel -and -not $tunnel.HasExited) {
        Stop-Process -Id $tunnel.Id
    }
    if ($server -and -not $server.HasExited) {
        Stop-Process -Id $server.Id
    }
}
