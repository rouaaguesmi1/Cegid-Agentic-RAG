const prometheusRagQuery = encodeURIComponent(
  "rag_request_count_total or rag_redis_up or rag_mlflow_up"
);

export const MONITORING_URLS = {
  grafana:
    process.env.NEXT_PUBLIC_GRAFANA_URL ??
    "http://localhost:3001/d/rag-metrics-1/rag-system-metrics",
  prometheus:
    process.env.NEXT_PUBLIC_PROMETHEUS_URL ??
    `http://localhost:9090/graph?g0.expr=${prometheusRagQuery}&g0.tab=1&g0.range_input=1h`,
  mlflow: process.env.NEXT_PUBLIC_MLFLOW_URL ?? "http://localhost:5000",
};

export function mlflowExperimentUrl(experimentId?: string | null) {
  if (!experimentId) return MONITORING_URLS.mlflow;
  return `${MONITORING_URLS.mlflow.replace(/\/$/, "")}/#/experiments/${experimentId}`;
}
