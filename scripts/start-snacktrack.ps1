# start-snacktrack.ps1
# Starts everything SnackTrack needs on the laptop with ONE command:
#   1. AWS SSO login (only if the old one has run out), for the S3 restaurant photos
#   2. Docker Desktop, then waits until the Docker engine is ready
#   3. The Docker containers (Kafka, Kafka UI, MongoDB, Mailpit, knowledge-db, Redis,
#      Prometheus, Grafana, Tempo, Loki) AND the notification microservice (#136)
#   4. One PowerShell window per program, each with the venv already activated:
#      API, status mover, emails, frontend
#
# Run it from the backend folder:
#   .\scripts\start-snacktrack.ps1          -> everything
#   .\scripts\start-snacktrack.ps1 -Quick   -> only the API and the frontend (enough for
#                                              sign up, log in, menus, owner and admin pages)
#
# To stop: Ctrl+C in each window, then "docker compose stop" (keeps the data).

# param = the script's options. [switch] = an on/off flag, off unless -Quick is typed.
param([switch]$Quick)

# The two project folders (change these if the folders move)
$Backend = "C:\Users\hasna\ITC-Projects\food-ordering-backend"
$Frontend = "C:\Users\hasna\ITC-Projects\food-ordering-frontend"
# Docker Desktop can be installed in different places: the first one that exists is used
$DockerPlaces = @(
    "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe",
    "$env:LOCALAPPDATA\Programs\Docker\Docker\Docker Desktop.exe",
    "C:\Program Files\Docker\Docker\Docker Desktop.exe"
)

# ---------- 1. AWS login ----------
# "aws sts get-caller-identity" asks AWS "who am I?". It fails when the SSO login has run out,
# so only then do we open the browser login. *> $null hides all its output.
Write-Host "1/4 Checking the AWS login..." -ForegroundColor Cyan
aws sts get-caller-identity --profile din *> $null
if ($LASTEXITCODE -ne 0) {
    Write-Host "    AWS login has run out: opening the browser (click Allow)" -ForegroundColor Yellow
    aws sso login --profile din
} else {
    Write-Host "    AWS login still valid"
}

# ---------- 2. Docker Desktop ----------
# "docker info" only works when the Docker engine is running.
Write-Host "2/4 Checking Docker..." -ForegroundColor Cyan
docker info *> $null
if ($LASTEXITCODE -ne 0) {
    # Test-Path = "does this file exist?"; Select-Object -First 1 = keep the first match
    $DockerApp = $DockerPlaces | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($DockerApp) {
        Write-Host "    Starting Docker Desktop (this takes about a minute)"
        Start-Process $DockerApp
    } else {
        Write-Host "    Docker Desktop not found: open it from the Start menu, the script waits" -ForegroundColor Yellow
    }
    # Ask again every 5 seconds, for up to 3 minutes
    $tries = 0
    do {
        Start-Sleep -Seconds 5
        $tries++
        docker info *> $null
    } while ($LASTEXITCODE -ne 0 -and $tries -lt 36)
    if ($LASTEXITCODE -ne 0) {
        Write-Host "    Docker did not start. Open Docker Desktop by hand, then run this script again." -ForegroundColor Red
        exit 1
    }
}
Write-Host "    Docker engine running"

# ---------- 3. Containers ----------
Write-Host "3/4 Starting the containers..." -ForegroundColor Cyan
Set-Location $Backend
# --build (#136): rebuild the notification-service image if its code changed
# (takes a second when nothing changed, because Docker re-uses the saved layers)
docker compose up -d --build

# ---------- 4. One window per program ----------
# Opens a new PowerShell window that goes to a folder, sets its title, (optionally) activates
# the venv and runs one command. -NoExit keeps the window open, so its log stays visible.
# The command is sent "encoded" (Base64) so quotes and semicolons inside it arrive unchanged.
function Start-Window($Title, $Folder, $Command, [switch]$Venv) {
    $script = "Set-Location '$Folder'; `$Host.UI.RawUI.WindowTitle = '$Title'; "
    if ($Venv) { $script += ".\.venv\Scripts\Activate.ps1; " }
    $script += $Command
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($script))
    Start-Process powershell -ArgumentList "-NoExit", "-EncodedCommand", $encoded
}

Write-Host "4/4 Opening the program windows..." -ForegroundColor Cyan
Start-Window "1 API" $Backend "python -m uvicorn app.main:app --reload --timeout-graceful-shutdown 3" -Venv
if (-not $Quick) {
    Start-Window "2 status mover" $Backend "python -m consumers.status_mover" -Venv
    # (#136) no window 3 any more: bell notifications are the notification microservice,
    # which runs in Docker (started by docker compose above)
    Start-Window "4 emails" $Backend "python -m consumers.emails" -Venv
}
Start-Window "5 frontend" $Frontend "npm run dev"

# Give the API and Vite a few seconds, then open the app in the browser
Start-Sleep -Seconds 8
Start-Process "http://localhost:5173"
Write-Host "SnackTrack is starting. API docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
