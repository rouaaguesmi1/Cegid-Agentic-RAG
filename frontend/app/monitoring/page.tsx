"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  ArrowLeft,
  BarChart3,
  Database,
  ExternalLink,
  LineChart,
  RefreshCw,
  Server,
  Terminal,
} from "lucide-react";
import { RequireAuth } from "@/components/ui/RequireAuth";
import { MonitoringLinks } from "@/components/layout/MonitoringLinks";
import { 
  getRedisLogs, 
  getMetrics, 
  getMetricsHistory, 
  getSystemHealth, 
  type SystemHealth, 
  type MetricsAggregate 
} from "@/lib/api";
import { useStore } from "@/lib/store";
import { MONITORING_URLS, mlflowExperimentUrl } from "@/lib/monitoring";
import { MetricsCards } from "@/components/panels/MetricsCards";
import { QueryHistoryChart } from "@/components/panels/QueryHistoryChart";
import { SessionLogViewer } from "@/components/panels/SessionLogViewer";

export default function MonitoringPage() {
  return <RequireAuth><MonitoringContent /></RequireAuth>;
}

function MonitoringContent() {
  const { user } = useStore();
  const [logPath, setLogPath] = useState("");
  const [logLines, setLogLines] = useState<string[]>([]);
  const [logMessage, setLogMessage] = useState<string | null>(null);
  const [loadingLogs, setLoadingLogs] = useState(false);

  // Live metrics and health states
  const [systemHealth, setSystemHealth] = useState<SystemHealth | null>(null);
  const [metrics, setMetrics] = useState<MetricsAggregate | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const mlflowRunCount = systemHealth?.mlflow?.run_count;
  const tools = [
    {
      label: "Grafana",
      description: "RAG latency, request rate, and quality dashboards.",
      href: MONITORING_URLS.grafana,
      icon: BarChart3,
    },
    {
      label: "Prometheus",
      description: "Preloaded RAG metrics and scrape target health.",
      href: MONITORING_URLS.prometheus,
      icon: LineChart,
    },
    {
      label: "MLflow",
      description:
        mlflowRunCount !== undefined
          ? `${mlflowRunCount} RAG experiment runs logged.`
          : "Experiment runs logged from each RAG query.",
      href: mlflowExperimentUrl(systemHealth?.mlflow?.experiment_id),
      icon: Activity,
    },
  ] as const;

  const loadLogs = () => {
    setLoadingLogs(true);
    getRedisLogs(300)
      .then((data) => {
        setLogPath(data.path);
        setLogLines(data.lines);
        setLogMessage(data.message ?? null);
      })
      .catch(() => {
        setLogMessage("Could not load Redis logs. Is the backend running?");
      })
      .finally(() => setLoadingLogs(false));
  };

  const loadTelemetry = async (showIndicator = false) => {
    if (showIndicator) setRefreshing(true);
    try {
      const [healthData, metricsData, historyData] = await Promise.all([
        getSystemHealth().catch(() => null),
        getMetrics().catch(() => null),
        getMetricsHistory(15).catch(() => []),
      ]);

      if (healthData) setSystemHealth(healthData);
      if (metricsData) setMetrics(metricsData);
      if (historyData) setHistory(historyData);
    } catch (e) {
      console.error("Telemetry update failed", e);
    } finally {
      if (showIndicator) setRefreshing(false);
    }
  };

  // Initial load
  useEffect(() => {
    if (user) {
      loadLogs();
      loadTelemetry(true);

      // Auto-poll telemetry every 8 seconds
      const timer = setInterval(() => {
        loadTelemetry(false);
      }, 8000);

      return () => clearInterval(timer);
    }
  }, [user?.id]);

  return (
    <div className="min-h-screen bg-surface-muted flex flex-col">
      <header className="h-14 bg-white border-b border-surface-border flex items-center justify-between px-6 shadow-sm flex-shrink-0">
        <div className="flex items-center gap-4">
          <Link href="/" className="p-2 -ml-2 rounded-lg hover:bg-surface-muted text-text-secondary transition-colors">
            <ArrowLeft size={18} />
          </Link>
          <div>
            <h1 className="text-sm font-bold text-text-primary leading-tight">Infrastructure Monitoring</h1>
            <p className="text-[10px] text-text-muted leading-tight">Grafana, Prometheus, MLflow, and Redis logs</p>
          </div>
        </div>
        <button
          onClick={() => {
            loadTelemetry(true);
            loadLogs();
          }}
          disabled={refreshing}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-surface-border bg-white text-xs font-semibold text-text-secondary hover:bg-slate-50 disabled:opacity-50 transition-colors"
        >
          <RefreshCw size={12} className={refreshing ? "animate-spin" : ""} />
          Refresh Stats
        </button>
      </header>

      <main className="flex-1 overflow-y-auto p-6">
        <div className="max-w-7xl mx-auto space-y-6">
          {/* Active Model / Config Banner */}
          {systemHealth && (
            <div className="bg-gradient-to-r from-blue-50 to-indigo-50 border border-blue-100 rounded-2xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-500/10 flex items-center justify-center text-blue-600">
                  <Server size={20} />
                </div>
                <div>
                  <h3 className="text-xs font-bold text-text-primary uppercase tracking-wide">RAG Inference Engine</h3>
                  <p className="text-xs text-text-muted mt-0.5">
                    Active Model: <span className="font-mono font-semibold text-blue-600">{systemHealth.active_model}</span>
                    <span className="mx-2">•</span>
                    Provider: <span className="font-semibold text-indigo-600 capitalize">{systemHealth.provider}</span>
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 animate-ping"></span>
                <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 absolute"></span>
                <span className="text-[11px] font-semibold text-emerald-600 ml-1.5">Scraping metrics via Prometheus API</span>
              </div>
            </div>
          )}

          {/* Core Performance KPI Metrics Cards */}
          <MetricsCards systemHealth={systemHealth} metrics={metrics} />

          {/* Main Content Split Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            {/* Left side: Performance History Charts & Telemetry */}
            <div className="lg:col-span-7 space-y-6">
              {/* SVG Performance Chart */}
              <section className="bg-white rounded-2xl border border-surface-border shadow-sm p-5">
                <h2 className="text-xs font-bold uppercase tracking-wider text-text-primary mb-4 flex items-center gap-2">
                  <LineChart size={14} className="text-blue-500" />
                  RAG Grounding & Latency Trends
                </h2>
                <QueryHistoryChart history={history} />
              </section>

              {/* Session Logs list */}
              <section className="bg-white rounded-2xl border border-surface-border shadow-sm p-5">
                <h2 className="text-xs font-bold uppercase tracking-wider text-text-primary mb-4 flex items-center gap-2">
                  <Terminal size={14} className="text-purple-500" />
                  Telemetry Session Logs
                </h2>
                <SessionLogViewer />
              </section>
            </div>

            {/* Right side: External Tools and Redis logs */}
            <div className="lg:col-span-5 space-y-6">
              {/* External Services links */}
              <section className="grid grid-cols-1 gap-4">
                {tools.map(({ label, description, href, icon: Icon }) => (
                  <a
                    key={label}
                    href={href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="bg-white rounded-2xl border border-surface-border shadow-sm p-4 hover:border-blue-300 hover:shadow transition-all group flex items-start gap-4"
                  >
                    <div className="w-10 h-10 rounded-xl bg-slate-100 flex items-center justify-center text-text-secondary group-hover:bg-blue-50 group-hover:text-blue-600 transition-colors flex-shrink-0">
                      <Icon size={20} />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-semibold text-text-primary group-hover:text-blue-600 transition-colors">{label}</h3>
                        <ExternalLink size={12} className="text-text-muted group-hover:text-blue-600" />
                      </div>
                      <p className="text-xs text-text-muted mt-1 leading-relaxed">{description}</p>
                    </div>
                  </a>
                ))}
              </section>

              {/* Redis Logs Console */}
              <section className="bg-white rounded-2xl border border-surface-border shadow-sm overflow-hidden">
                <div className="flex items-center justify-between p-4 border-b border-surface-border bg-slate-50">
                  <div className="flex items-center gap-2">
                    <Database size={15} className="text-blue-500" />
                    <div>
                      <h2 className="text-xs font-bold uppercase tracking-wide text-text-primary">Redis Logs Console</h2>
                      {logPath && <p className="text-[9px] text-text-muted font-mono truncate max-w-[240px] mt-0.5">{logPath}</p>}
                    </div>
                  </div>
                  <button
                    onClick={loadLogs}
                    disabled={loadingLogs}
                    className="inline-flex items-center gap-1.5 text-xs text-blue-600 hover:underline disabled:opacity-50"
                  >
                    <RefreshCw size={11} className={loadingLogs ? "animate-spin" : ""} />
                    Refresh
                  </button>
                </div>
                <div className="p-4">
                  {logMessage && (
                    <p className="text-xs text-text-muted mb-3 bg-surface-muted rounded-lg p-2.5 border border-surface-border">
                      {logMessage}
                    </p>
                  )}
                  <pre className="text-[10px] leading-relaxed font-mono bg-slate-950 text-slate-200 rounded-xl p-3 max-h-[300px] overflow-auto whitespace-pre-wrap">
                    {logLines.length > 0 ? logLines.join("") : "No log lines found."}
                  </pre>
                </div>
              </section>
            </div>
          </div>
        </div>
      </main>

      <MonitoringLinks compact />
    </div>
  );
}
