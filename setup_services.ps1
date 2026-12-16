# setup_services.ps1
# This script downloads, extracts, and configures Redis, Grafana, and Prometheus natively on Windows.

$ProgressPreference = 'SilentlyContinue'
$baseDir = $PSScriptRoot
$servicesDir = Join-Path $baseDir "services"
$downloadsDir = Join-Path $servicesDir "downloads"

# Create directories
$dirs = @(
    $servicesDir,
    $downloadsDir,
    (Join-Path $servicesDir "redis"),
    (Join-Path $servicesDir "prometheus"),
    (Join-Path $servicesDir "grafana"),
    (Join-Path $baseDir "logs"),
    (Join-Path $baseDir "logs\redis")
)
foreach ($dir in $dirs) {
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
        Write-Output "Created directory: $dir"
    }
}

# URLs to download
$redisUrl = "https://github.com/tporadowski/redis/releases/download/v5.0.14.1/Redis-x64-5.0.14.1.zip"
$prometheusUrl = "https://github.com/prometheus/prometheus/releases/download/v2.53.1/prometheus-2.53.1.windows-amd64.zip"
$grafanaUrl = "https://dl.grafana.com/oss/release/grafana-11.1.0.windows-amd64.zip"

$redisZip = Join-Path $downloadsDir "redis.zip"
$prometheusZip = Join-Path $downloadsDir "prometheus.zip"
$grafanaZip = Join-Path $downloadsDir "grafana.zip"

# Download helper
function Download-File($url, $dest) {
    if (-not (Test-Path $dest)) {
        Write-Output "Downloading $url to $dest..."
        Invoke-WebRequest -Uri $url -OutFile $dest
        Write-Output "Download complete."
    } else {
        Write-Output "$dest already exists, skipping download."
    }
}

# 1. Download components
Download-File $redisUrl $redisZip
Download-File $prometheusUrl $prometheusZip
Download-File $grafanaUrl $grafanaZip

# Extraction helper
function Extract-Archive-Clean($zipPath, $destDir, $nestedFolderPrefix) {
    Write-Output "Extracting $zipPath..."
    $tempExtract = Join-Path $downloadsDir ("temp_" + (Get-Item $zipPath).BaseName)
    if (Test-Path $tempExtract) {
        Remove-Item -Path $tempExtract -Recurse -Force | Out-Null
    }
    New-Item -ItemType Directory -Path $tempExtract -Force | Out-Null
    
    Expand-Archive -Path $zipPath -DestinationPath $tempExtract -Force
    
    # Check if there is a single nested folder inside the extraction directory
    $nestedDirs = Get-ChildItem -Path $tempExtract -Directory
    if ($nestedDirs.Count -eq 1 -and $nestedDirs[0].Name -like "$nestedFolderPrefix*") {
        Write-Output "Found nested folder $($nestedDirs[0].FullName), moving contents to $destDir..."
        Get-ChildItem -Path $nestedDirs[0].FullName | ForEach-Object {
            $destItem = Join-Path $destDir $_.Name
            if (Test-Path $destItem) {
                Remove-Item -Path $destItem -Recurse -Force | Out-Null
            }
            Move-Item -Path $_.FullName -Destination $destDir -Force
        }
    } else {
        Write-Output "Moving contents to $destDir..."
        Get-ChildItem -Path $tempExtract | ForEach-Object {
            $destItem = Join-Path $destDir $_.Name
            if (Test-Path $destItem) {
                Remove-Item -Path $destItem -Recurse -Force | Out-Null
            }
            Move-Item -Path $_.FullName -Destination $destDir -Force
        }
    }
    
    Remove-Item -Path $tempExtract -Recurse -Force | Out-Null
    Write-Output "Extraction complete for $destDir."
}

# 2. Extract components
Extract-Archive-Clean $redisZip (Join-Path $servicesDir "redis") "redis"
Extract-Archive-Clean $prometheusZip (Join-Path $servicesDir "prometheus") "prometheus"
Extract-Archive-Clean $grafanaZip (Join-Path $servicesDir "grafana") "grafana"

# 3. Configure Prometheus
Write-Output "Configuring Prometheus..."
$promSrcConfig = Join-Path $baseDir "grafana\prometheus.yml"
$promDestConfig = Join-Path $servicesDir "prometheus\prometheus.yml"
if (Test-Path $promSrcConfig) {
    $content = Get-Content $promSrcConfig -Raw
    $content = $content -replace "host.docker.internal:8000", "localhost:8000"
    $content | Set-Content $promDestConfig -Force
    Write-Output "Prometheus configuration created at $promDestConfig"
} else {
    Write-Warning "Source prometheus.yml not found at $promSrcConfig"
}

# 4. Configure Grafana
Write-Output "Configuring Grafana..."
$grafanaDestDir = Join-Path $servicesDir "grafana"
$grafanaConfDir = Join-Path $grafanaDestDir "conf"
$customIniPath = Join-Path $grafanaConfDir "custom.ini"

# Create custom.ini
$customIniContent = @"
[server]
http_port = 3001

[security]
admin_password = admin
allow_embedding = true

[users]
allow_sign_up = false

[auth.anonymous]
enabled = true
org_role = Viewer
"@
$customIniContent | Set-Content $customIniPath -Force
Write-Output "Grafana custom.ini created at $customIniPath"

# Provisioning folders setup
$grafanaSrcProv = Join-Path $baseDir "grafana\provisioning"
$grafanaDestProv = Join-Path $grafanaConfDir "provisioning"

if (Test-Path $grafanaSrcProv) {
    if (Test-Path $grafanaDestProv) {
        Remove-Item -Path $grafanaDestProv -Recurse -Force | Out-Null
    }
    Copy-Item -Path $grafanaSrcProv -Destination $grafanaDestProv -Recurse -Force
    Write-Output "Copied provisioning directory to $grafanaDestProv"
    
    # Adjust datasources/prometheus.yaml URL
    $dsYaml = Join-Path $grafanaDestProv "datasources\prometheus.yaml"
    if (Test-Path $dsYaml) {
        $content = Get-Content $dsYaml -Raw
        $content = $content -replace "http://prometheus:9090", "http://localhost:9090"
        $content | Set-Content $dsYaml -Force
        Write-Output "Updated $dsYaml datasource URL to localhost"
    }
    
    # Adjust dashboards/dashboards.yaml paths
    $dbYaml = Join-Path $grafanaDestProv "dashboards\dashboards.yaml"
    if (Test-Path $dbYaml) {
        $content = Get-Content $dbYaml -Raw
        $dashboardPath = "conf/provisioning/dashboards"
        $content = $content -replace "/etc/grafana/provisioning/dashboards", $dashboardPath
        $content | Set-Content $dbYaml -Force
        Write-Output "Updated $dbYaml dashboard path to $dashboardPath"
    }
} else {
    Write-Warning "Source provisioning directory not found at $grafanaSrcProv"
}

Write-Output "All services successfully downloaded and configured!"
