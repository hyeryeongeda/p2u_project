$ErrorActionPreference = 'SilentlyContinue'

# DEBUG: unconditional log to verify hook invocation
$logLine = "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') mark hook fired (cwd=$(Get-Location))`n"
Add-Content -Path "$env:USERPROFILE\claude-hook-debug.log" -Value $logLine -Encoding UTF8

$dir = '.claude'
if (-not (Test-Path $dir)) {
    New-Item -Path $dir -ItemType Directory -Force | Out-Null
}

$marker = Join-Path $dir '.code-edited'
New-Item -Path $marker -ItemType File -Force | Out-Null

exit 0
