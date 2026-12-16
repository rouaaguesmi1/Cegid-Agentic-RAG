# Monitoring stack configuration

This folder holds Prometheus scrape configs and Grafana provisioning for the RAG system. The project supports **local (native)** and **Docker** setups.

## Config files

| File | Use |
| --- | --- |
| `prometheus.yml` | **Local** Prometheus — scrapes `localhost:8000` |
| `prometheus.docker.yml` | **Docker** Prometheus — scrapes `host.docker.internal:8000` |
| `provisioning/` | **Local** Grafana datasources + dashboards |
| `provisioning-docker/` | **Docker** Grafana (Prometheus at `http://prometheus:9090`) |

## Local setup (recommended for development)

### 1. Redis

Install Redis via WSL2 or [Memurai](https://www.memurai.com/) on Windows. Point logs to the project folder:

```conf
logfile C:/Users/you/OneDrive/Documents/rag-system/logs/redis/redis.log
appendonly yes
```

Default connection: `localhost:6379` (already used by `backend/infra/cache.py`).

### 2. Prometheus

1. Download the Windows binary from [prometheus.io/download](https://prometheus.io/download/).
2. Run from the project root:

```powershell
prometheus.exe --config.file="grafana\prometheus.yml"
```

3. Verify target at `http://localhost:9090/targets` (backend must be on port 8000).

### 3. Grafana

1. Install Grafana for Windows from [grafana.com/grafana/download](https://grafana.com/grafana/download/).
2. Set port **3001** in `conf/grafana.ini` (avoids clash with Next.js on 3000):

```ini
[server]
http_port = 3001
```

3. Copy `grafana/provisioning/` into your Grafana install `conf/provisioning/`.
4. Start Grafana and open `http://localhost:3001`.
5. Dashboard: `http://localhost:3001/d/rag-metrics-1/rag-system-metrics`

The grounding gauge shows word overlap between answer and sources. It is a proxy, not a hallucination detector.

### 4. MLflow

Runs are stored in the project-level SQLite tracking database `mlflow.db`, with artifacts under `mlruns/`. Start the UI from the backend venv:

```powershell
cd backend
.\venv\Scripts\Activate.ps1
mlflow ui --backend-store-uri "sqlite:///C:/path/to/rag-system/mlflow.db" --default-artifact-root "C:/path/to/rag-system/mlruns" --port 5000
```

Or use the helper script:

```powershell
.\scripts\start-monitoring-local.ps1
```

### 5. Frontend links

The app footer and `/monitoring` page link to Grafana, Prometheus, MLflow, and Redis logs. Configure URLs in `frontend/.env.local`.

## Docker setup (optional)

From the project root. The Grafana password is required, and all ports are only reachable from this machine:

```powershell
# or put GRAFANA_ADMIN_PASSWORD=... in a .env file at the project root
$env:GRAFANA_ADMIN_PASSWORD = "choose-a-password"
docker compose up -d
```

Docker uses `prometheus.docker.yml` and `provisioning-docker/` automatically.

Do **not** run Docker and native Prometheus/Grafana on the same ports at the same time.

## Startup order

1. Redis (optional — backend falls back to in-memory cache)
2. Backend (`uvicorn main:app --reload --port 8000`)
3. Prometheus
4. Grafana
5. MLflow UI
6. Frontend (`npm run dev`)
