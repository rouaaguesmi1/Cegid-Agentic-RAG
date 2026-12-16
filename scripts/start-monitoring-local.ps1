# Start local monitoring services (Prometheus + MLflow UI).
# Redis and Grafana must be installed separately. See grafana/README.md.

$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
$PrometheusConfig = Join-Path $Root "grafana\prometheus.yml"
$MlflowDbUri = "sqlite:///$($Root -replace '\\','/')/mlflow.db"
$MlflowArtifacts = Join-Path $Root "mlruns"
$VenvPython = Join-Path $Root "backend\venv\Scripts\python.exe"
$BundledPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"

function Test-CommandWorks($CommandPath) {
    try {
        & $CommandPath --version *> $null
        return $LASTEXITCODE -eq 0
    } catch {
        return $false
    }
}

Write-Host "RAG System local monitoring" -ForegroundColor Cyan
Write-Host ""
Write-Host "Prerequisites:" -ForegroundColor Yellow
Write-Host "  Redis      localhost:6379"
Write-Host "  Prometheus binary on PATH or PROMETHEUS_BIN"
Write-Host "  Grafana    localhost:3001 with grafana/provisioning copied to conf/provisioning"
Write-Host ""

$PromBin = if ($env:PROMETHEUS_BIN) { $env:PROMETHEUS_BIN } else { "prometheus" }

$PythonExe = $null
foreach ($candidate in @($VenvPython, $BundledPython)) {
    if ((Test-Path $candidate) -and (Test-CommandWorks $candidate)) {
        $PythonExe = $candidate
        break
    }
}
if (-not $PythonExe) {
    throw "No working Python interpreter found for MLflow. Recreate backend\venv or install Python 3.12."
}

$VenvSitePackages = Join-Path $Root "backend\venv\Lib\site-packages"
$OldPythonPath = [Environment]::GetEnvironmentVariable("PYTHONPATH", "Process")
$PythonPathParts = @($VenvSitePackages, (Join-Path $Root "backend"))
if ($OldPythonPath) { $PythonPathParts += $OldPythonPath }
[Environment]::SetEnvironmentVariable("PYTHONPATH", ($PythonPathParts -join ";"), "Process")

Write-Host "Starting Prometheus (config: grafana/prometheus.yml)..." -ForegroundColor Green
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "& `"$PromBin`" --config.file=`"$PrometheusConfig`""
)

Write-Host "Starting MLflow UI on http://localhost:5000 ..." -ForegroundColor Green
Start-Process powershell -ArgumentList @(
    "-NoExit",
    "-Command",
    "& `"$PythonExe`" -m mlflow ui --backend-store-uri `"$MlflowDbUri`" --default-artifact-root `"$MlflowArtifacts`" --port 5000"
)

Write-Host ""
Write-Host "URLs:" -ForegroundColor Cyan
Write-Host "  Prometheus  http://localhost:9090"
Write-Host "  MLflow      http://localhost:5000"
Write-Host "  Grafana     http://localhost:3001"
Write-Host "  Redis logs  http://localhost:3000/monitoring"
