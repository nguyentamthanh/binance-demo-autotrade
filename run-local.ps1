$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BotDir = Join-Path $RootDir "python-bot"
$BotPort = if ($env:BOT_PORT) { $env:BOT_PORT } else { "8000" }
$FePort = if ($env:FE_PORT) { $env:FE_PORT } else { "3000" }
$BotApiBase = if ($env:NEXT_PUBLIC_BOT_API_BASE) { $env:NEXT_PUBLIC_BOT_API_BASE } else { "http://127.0.0.1:$BotPort" }
$Python = Join-Path $BotDir ".venv\Scripts\python.exe"
$LogDir = Join-Path $RootDir ".qoder\local-run"

if (!(Test-Path $Python)) {
  throw "Missing Python venv: $Python"
}

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$BeOut = Join-Path $LogDir "be-$Stamp.out.log"
$BeErr = Join-Path $LogDir "be-$Stamp.err.log"
$FeOut = Join-Path $LogDir "fe-$Stamp.out.log"
$FeErr = Join-Path $LogDir "fe-$Stamp.err.log"

Write-Host "Starting Python BE on http://127.0.0.1:$BotPort"
$Be = Start-Process `
  -FilePath $Python `
  -ArgumentList "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", $BotPort `
  -WorkingDirectory $BotDir `
  -RedirectStandardOutput $BeOut `
  -RedirectStandardError $BeErr `
  -WindowStyle Hidden `
  -PassThru

Write-Host "Starting React FE on http://127.0.0.1:$FePort"
$FeCommand = "set NEXT_PUBLIC_BOT_API_BASE=$BotApiBase&& npm run dev -- --hostname 127.0.0.1 --port $FePort"
$Fe = Start-Process `
  -FilePath "cmd.exe" `
  -ArgumentList "/c", $FeCommand `
  -WorkingDirectory $RootDir `
  -RedirectStandardOutput $FeOut `
  -RedirectStandardError $FeErr `
  -WindowStyle Hidden `
  -PassThru

Start-Sleep -Seconds 5

Write-Host ""
Write-Host "Python BE PID: $($Be.Id)"
Write-Host "React FE  PID: $($Fe.Id)"
Write-Host "Python BE URL: http://127.0.0.1:$BotPort"
Write-Host "React FE  URL: http://127.0.0.1:$FePort"
Write-Host "BE log: $BeOut"
Write-Host "FE log: $FeOut"
Write-Host ""
Write-Host "Open http://127.0.0.1:$FePort for the React dashboard."
