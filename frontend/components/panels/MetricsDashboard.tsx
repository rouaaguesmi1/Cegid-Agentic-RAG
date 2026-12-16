"use client";
import { useEffect, useState } from "react";
import { BarChart3, Zap, MessageSquare, ThumbsUp, Target, Search, SearchX, Clock, AlertTriangle, Hash } from "lucide-react";
import { getMetrics, getMetricsHistory, type MetricsAggregate } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import { num, pct, secs } from "@/lib/format";
import { SessionLogViewer } from "./SessionLogViewer";
import { SourceTrace } from "./SourceTrace";
import clsx from "clsx";

type Tab = "overview" | "explain" | "sessions";

export function MetricsDashboard() {
  const { t } = useTranslation();
  const [m, setM] = useState<MetricsAggregate | null>(null);
  const [history, setHistory] = useState<any[]>([]);
  const [tab, setTab] = useState<Tab>("overview");

  useEffect(() => {
    getMetrics().then(setM).catch(() => {});
    getMetricsHistory(5).then(setHistory).catch(() => {});
  }, []);

  if (!m) return null;

  const ev = m.evaluation;
  const rated = (m.feedback?.up ?? 0) + (m.feedback?.down ?? 0);
  const cards = [
    { icon: <MessageSquare size={15} />, label: "Queries", value: String(m.total_queries ?? 0), color: "text-cegid-blue" },
    { icon: <BarChart3 size={15} />, label: t("similarity"), value: pct(m.avg_similarity), color: "text-indigo-600" },
    { icon: <Search size={15} />, label: t("topSimilarity"), value: pct(m.avg_top_similarity), color: "text-blue-600" },
    { icon: <AlertTriangle size={15} />, label: t("grounding"), value: pct(m.avg_grounding), color: "text-yellow-600", hint: t("groundingHint") },
    { icon: <SearchX size={15} />, label: t("notFoundRate"), value: pct(m.not_found_rate), color: "text-red-500" },
    { icon: <Clock size={15} />, label: "Retrieval", value: secs(m.avg_retrieval_ms, 1), color: "text-cyan-600" },
    { icon: <Zap size={15} />, label: "Generation", value: secs(m.avg_generation_ms, 1), color: "text-orange-500" },
    { icon: <Hash size={15} />, label: "Avg Tokens", value: num(m.avg_tokens_total), color: "text-text-secondary" },
    { icon: <ThumbsUp size={15} />, label: "Positive feedback", value: rated ? pct(m.feedback_ratio) : "n/a", color: "text-green-600" },
  ];
  const tabs: [Tab, string][] = [["overview", "Overview"], ["explain", t("explainability")], ["sessions", "Session Logs"]];

  return (
    <div className="flex flex-col border-b border-cegid-blue-pale bg-cegid-blue-bg p-3 gap-3">
      <h3 className="text-xs font-semibold text-text-primary uppercase tracking-wider flex items-center gap-1.5">
        <BarChart3 size={14} className="text-cegid-blue" /> Observability Dashboard
      </h3>
      <div className="flex border-b border-surface-border">
        {tabs.map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={clsx("px-4 py-2 text-xs font-medium",
              tab === key ? "border-b-2 border-cegid-blue text-cegid-blue" : "text-text-muted hover:text-text-primary")}>
            {label}
          </button>
        ))}
      </div>

      {tab === "overview" && (
        <>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
            {cards.map((c) => (
              <div key={c.label} title={c.hint} className="bg-white rounded-xl px-3 py-2.5 shadow-card flex items-center gap-2.5">
                <span className={c.color}>{c.icon}</span>
                <div>
                  <p className="text-[10px] text-text-muted leading-tight">{c.label}</p>
                  <p className="text-sm font-bold text-text-primary mt-0.5">{c.value}</p>
                </div>
              </div>
            ))}
          </div>
          <p className="text-[10px] text-text-muted">{t("grounding")}: {t("groundingHint")}</p>
          <div className="bg-white rounded-xl px-3 py-2.5 shadow-card">
            <p className="text-xs font-semibold text-text-primary flex items-center gap-1.5">
              <Target size={14} className="text-cegid-blue" /> {t("evaluation")}
            </p>
            {ev ? (
              <>
                <div className="flex flex-wrap gap-x-6 gap-y-1 mt-1.5 text-xs text-text-secondary">
                  <span>{t("precision")}: <b>{pct(ev.precision_at_k)}</b></span>
                  <span>{t("recall")}: <b>{pct(ev.recall_at_k)}</b></span>
                  <span>{t("hitRate")}: <b>{pct(ev.hit_rate)}</b></span>
                  <span>MRR: <b>{num(ev.mrr, 2)}</b></span>
                </div>
                <p className="text-[10px] text-text-muted mt-1">
                  {t("evaluationInfo").replace("{n}", String(ev.n_questions)).replace("{k}", String(ev.k))
                    .replace("{date}", new Date(ev.run_at).toLocaleDateString())}
                </p>
              </>
            ) : <p className="text-xs text-text-muted mt-1">{t("notEvaluated")}</p>}
          </div>
        </>
      )}

      {tab === "explain" && (
        <div className="bg-white rounded-xl p-4 shadow-card animate-fade-in max-h-[420px] overflow-y-auto space-y-4">
          {history.length === 0 && <p className="text-xs text-text-muted">{t("noHistory")}</p>}
          {history.map((h, i) => {
            const trace = h.explainability_trace ?? h.retrieval_logs ?? [];
            return (
              <div key={h.request_id ?? i} className="border border-surface-border rounded-lg p-3 text-xs">
                <p className="font-medium text-text-primary mb-2">Q: {h.query}</p>
                {trace.length > 0
                  ? <SourceTrace requestId={h.request_id} query={h.query} trace={trace} />
                  : <p className="text-text-muted">{t("noTrace")}</p>}
              </div>
            );
          })}
        </div>
      )}

      {tab === "sessions" && <SessionLogViewer />}
    </div>
  );
}
