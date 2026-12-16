# run_services.ps1
# Start the RAG backend plus Redis, Prometheus, Grafana, and MLflow natively on Windows.
#
#   .\run_services.ps1          start everything (restarts what this script started before)
#   .\run_services.ps1 -Stop    stop what this script started
#
# Started processes are recorded in logs\services.json. Nothing else is ever stopped:
# if a port is already used by another program, that service is skipped.
# The Grafana admin password comes from GRAFANA_ADMIN_PASSWORD (environment or .env here).

param([switch]$Stop)

$ErrorActionPreference = "Stop"

$baseDir = $PSScriptRoot
$servicesDir = Join-Path $baseDir "services"
$logsDir = Join-Path $baseDir "logs"
$redisLogDir = Join-Path $logsDir "redis"

# Some shells expose both Path and PATH. Start-Process treats those as
# duplicate keys on Windows, so normalize before launching child services.
$processPath = [Environment]::GetEnvironmentVariable("Path", "Process")
if (-not $processPath) {
    $processPath = [Environment]::GetEnvironmentVariable("PATH", "Process")
}
if ($processPath) {
    [Environment]::SetEnvironmentVariable("PATH", $null, "Process")
    [Environment]::SetEnvironmentVariable("Path", $processPath, "Process")
}

New-Item -ItemType Directory -Path $logsDir -Force | Out-Null
New-Item -ItemType Directory -Path $redisLogDir -Force | Out-Null

function Test-CommandWorks($CommandPath) {
    try {
        & $CommandPath -c "print('ok')" *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

function Test-HttpOk($Url) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing $Url -TimeoutSec 3
        return $response.StatusCode -ge 200 -and $response.StatusCode -lt 500
    } catch {
        return $false
    }
}

$pidFile = Join-Path $logsDir "services.json"

function Stop-TrackedServices {
    if (-not (Test-Path $pidFile)) { return }
    # Assigned first: PowerShell 5.1 emits a JSON array as one object in a pipeline.
    $entries = Get-Content $pidFile -Raw | ConvertFrom-Json
    foreach ($entry in $entries) {
        $process = Get-Process -Id $entry.Id -ErrorAction SilentlyContinue
        # Windows reuses process ids, so the start time has to match as well.
        if ($process -and $process.StartTime.ToUniversalTime().Ticks -eq [long]$entry.StartTicks) {
            Write-Host "Stopping $($entry.Name) (PID $($entry.Id))..."
            # /T: venv python and mlflow run the real server in a child process.
            & taskkill.exe /PID $entry.Id /T /F | Out-Null
        }
    }
    Remove-Item $pidFile -Force
}

function Test-PortInUse([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

$started = New-Object System.Collections.ArrayList

function Start-TrackedService([string]$Name, [int]$Port, [hashtable]$Options) {
    if (Test-PortInUse $Port) {
        Write-Warning "Port $Port is already in use by another process; $Name was not started."
        return
    }
    if (-not (Get-Command $Options.FilePath -ErrorAction SilentlyContinue)) {
        Write-Warning "$($Options.FilePath) not found; $Name was not started. Run setup_services.ps1."
        return
    }
    Write-Host "Starting $Name on port $Port..."
    $process = Start-Process @Options -WindowStyle Hidden -PassThru
    [void]$started.Add([pscustomobject]@{
        Name = $Name
        Id = $process.Id
        StartTicks = $process.StartTime.ToUniversalTime().Ticks.ToString()
    })
    # Saved after every start so that a later failure cannot leave orphans.
    ConvertTo-Json @($started) | Set-Content $pidFile -Encoding utf8
}

if ($Stop) {
    Stop-TrackedServices
    return
}

$venvPython = Join-Path $baseDir "backend\venv\Scripts\python.exe"
$bundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
$pythonExe = $null
foreach ($candidate in @($venvPython, $bundledPython)) {
    if ((Test-Path $candidate) -and (Test-CommandWorks $candidate)) {
        $pythonExe = $candidate
        break
    }
}
if (-not $pythonExe) {
    throw "No working Python interpreter found. Recreate backend\venv or install Python 3.12."
}

$venvSitePackages = Join-Path $baseDir "backend\venv\Lib\site-packages"
$oldPythonPath = [Environment]::GetEnvironmentVariable("PYTHONPATH", "Process")
$newPythonPathParts = @($venvSitePackages, (Join-Path $baseDir "backend"))
if ($oldPythonPath) { $newPythonPathParts += $oldPythonPath }
[Environment]::SetEnvironmentVariable("PYTHONPATH", ($newPythonPathParts -join ";"), "Process")

Stop-TrackedServices
Start-Sleep -Seconds 2

# 1. Start Redis
$redisExe = Join-Path $servicesDir "redis\redis-server.exe"
$redisLog = Join-Path $redisLogDir "redis.log"
$redisOut = Join-Path $logsDir "redis_stdout.log"
$redisErr = Join-Path $logsDir "redis_stderr.log"
Start-TrackedService "Redis" 6379 @{
    FilePath = $redisExe
    ArgumentList = "--bind 127.0.0.1 --port 6379 --appendonly yes --dir `"$baseDir`" --logfile `"$redisLog`""
    WorkingDirectory = $baseDir
    RedirectStandardOutput = $redisOut
    RedirectStandardError = $redisErr
}

# 2. Start backend
Start-TrackedService "Backend" 8000 @{
    FilePath = $pythonExe
    ArgumentList = "-m uvicorn main:app --host 127.0.0.1 --port 8000"
    WorkingDirectory = (Join-Path $baseDir "backend")
    RedirectStandardOutput = (Join-Path $logsDir "backend_stdout.log")
    RedirectStandardError = (Join-Path $logsDir "backend_stderr.log")
}

# 3. Start Prometheus
$promExe = Join-Path $servicesDir "prometheus\prometheus.exe"
$promCfg = Join-Path $servicesDir "prometheus\prometheus.yml"
$promSrcCfg = Join-Path $baseDir "grafana\prometheus.yml"
$promDb = Join-Path $servicesDir "prometheus\data"
$promOut = Join-Path $logsDir "prometheus_stdout.log"
$promErr = Join-Path $logsDir "prometheus_stderr.log"
New-Item -ItemType Directory -Path $promDb -Force | Out-Null
if (Test-Path $promSrcCfg) {
    $promConfig = Get-Content $promSrcCfg -Raw
    $promConfig = $promConfig -replace "localhost:8000", "127.0.0.1:8000"
    if ($promConfig -notmatch "job_name:\s*['""]prometheus['""]") {
        $promConfig += @"

  - job_name: 'prometheus'
    static_configs:
      - targets: ['127.0.0.1:9090']
"@
    }
    $promConfig | Set-Content $promCfg -Force
}
Start-TrackedService "Prometheus" 9090 @{
    FilePath = $promExe
    ArgumentList = "--config.file=`"$promCfg`" --storage.tsdb.path=`"$promDb`" --web.listen-address=127.0.0.1:9090"
    WorkingDirectory = (Split-Path -Parent $promExe)
    RedirectStandardOutput = $promOut
    RedirectStandardError = $promErr
}

# 4. Start Grafana
$grafanaExe = Join-Path $servicesDir "grafana\bin\grafana-server.exe"
$grafanaHome = Join-Path $servicesDir "grafana"
$grafanaCfg = Join-Path $servicesDir "grafana\conf\custom.ini"
$grafanaSrcProv = Join-Path $baseDir "grafana\provisioning"
$grafanaDestProv = Join-Path $grafanaHome "conf\provisioning"
$grafanaDashboardsDir = Join-Path $grafanaDestProv "dashboards"
$grafanaOut = Join-Path $logsDir "grafana_stdout.log"
$grafanaErr = Join-Path $logsDir "grafana_stderr.log"

if (Test-Path $grafanaSrcProv) {
    if (Test-Path $grafanaDestProv) {
        Remove-Item -Path $grafanaDestProv -Recurse -Force | Out-Null
    }
    Copy-Item -Path $grafanaSrcProv -Destination $grafanaDestProv -Recurse -Force

    $dashboardYaml = Join-Path $grafanaDashboardsDir "dashboards.yaml"
    if (Test-Path $dashboardYaml) {
        (Get-Content $dashboardYaml -Raw) `
            -replace "/etc/grafana/provisioning/dashboards", "conf/provisioning/dashboards" `
            | Set-Content $dashboardYaml -Force
    }

    New-Item -ItemType Directory -Path (Join-Path $grafanaDestProv "plugins") -Force | Out-Null
    New-Item -ItemType Directory -Path (Join-Path $grafanaDestProv "alerting") -Force | Out-Null

    $datasourceYaml = Join-Path $grafanaDestProv "datasources\prometheus.yaml"
    if (Test-Path $datasourceYaml) {
        (Get-Content $datasourceYaml -Raw) `
            -replace "http://prometheus:9090", "http://localhost:9090" `
            | Set-Content $datasourceYaml -Force
    }
}

# GF_* variables override custom.ini. The password is only applied when Grafana
# creates its database; change an existing one in Grafana itself.
$env:GF_SERVER_HTTP_ADDR = "127.0.0.1"
$rootEnv = Join-Path $PSScriptRoot ".env"
if (-not $env:GRAFANA_ADMIN_PASSWORD -and (Test-Path $rootEnv)) {
    $line = Get-Content $rootEnv | Where-Object { $_ -match '^GRAFANA_ADMIN_PASSWORD=' } | Select-Object -First 1
    if ($line) { $env:GRAFANA_ADMIN_PASSWORD = ($line -split '=', 2)[1].Trim() }
}
if ($env:GRAFANA_ADMIN_PASSWORD) {
    $env:GF_SECURITY_ADMIN_PASSWORD = $env:GRAFANA_ADMIN_PASSWORD
} else {
    Write-Warning "GRAFANA_ADMIN_PASSWORD is not set; Grafana uses the password in custom.ini."
}
Start-TrackedService "Grafana" 3001 @{
    FilePath = $grafanaExe
    ArgumentList = "--homepath `"$grafanaHome`" --config `"$grafanaCfg`""
    WorkingDirectory = $grafanaHome
    RedirectStandardOutput = $grafanaOut
    RedirectStandardError = $grafanaErr
}

# 5. Start MLflow
$mlflowOut = Join-Path $logsDir "mlflow_stdout.log"
$mlflowErr = Join-Path $logsDir "mlflow_stderr.log"
$mlflowDb = Join-Path $baseDir "mlflow.db"
$mlrunsDir = Join-Path $baseDir "mlruns"
New-Item -ItemType Directory -Path $mlrunsDir -Force | Out-Null
$mlflowDbUri = "sqlite:///$($mlflowDb -replace '\\','/')"

Start-TrackedService "MLflow" 5000 @{
    FilePath = $pythonExe
    ArgumentList = "-m mlflow ui --host 127.0.0.1 --port 5000 --backend-store-uri `"$mlflowDbUri`" --default-artifact-root `"$mlrunsDir`""
    WorkingDirectory = $baseDir
    RedirectStandardOutput = $mlflowOut
    RedirectStandardError = $mlflowErr
}

Start-Sleep -Seconds 5

for ($i = 0; $i -lt 18; $i++) {
    if (Test-HttpOk "http://127.0.0.1:8000/metrics") { break }
    Start-Sleep -Seconds 2
}

$backendOk = Test-HttpOk "http://127.0.0.1:8000/metrics"
$prometheusOk = Test-HttpOk "http://127.0.0.1:9090/-/ready"
$mlflowOk = Test-HttpOk "http://127.0.0.1:5000"

Write-Host "`nStarted in the background: $(($started | ForEach-Object Name) -join ', ')"
Write-Host "--------------------------------------------------------"
Write-Host "Service URLs / access points:"
Write-Host "- Backend:    http://localhost:8000  status: $backendOk"
Write-Host "- Redis:      localhost:6379"
Write-Host "- Prometheus: http://localhost:9090  status: $prometheusOk"
Write-Host "- Grafana:    http://localhost:3001  (user: admin)"
Write-Host "- MLflow:     http://localhost:5000  status: $mlflowOk"
Write-Host "--------------------------------------------------------"
Write-Host "Logs are saved in the '$logsDir' directory."
Write-Host "To stop them, run: .\run_services.ps1 -Stop"
