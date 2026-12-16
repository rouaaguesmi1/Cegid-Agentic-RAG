"use client";
import React from "react";
import { 
  MessageSquare, 
  Target, 
  Clock, 
  ShieldCheck, 
  ThumbsUp, 
  Database,
  Cpu,
  Layers,
  Heart
} from "lucide-react";
import { useTranslation } from "@/lib/i18n";
import { num, pct, secs, isNumber } from "@/lib/format";
import { type SystemHealth, type MetricsAggregate } from "@/lib/api";

interface MetricsCardsProps {
  systemHealth: SystemHealth | null;
  metrics: MetricsAggregate | null;
}

export function MetricsCards({ systemHealth, metrics }: MetricsCardsProps) {
  const { t } = useTranslation();
  const ev = metrics?.evaluation;
  const formatUptime = (seconds: number) => {
    if (!seconds) return "0s";
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const s = seconds % 60;
    if (h > 0) return `${h}h ${m}m`;
    if (m > 0) return `${m}m ${s}s`;
    return `${s}s`;
  };

  const cards = [
    {
      title: "System Status",
      value: systemHealth?.status ? "ONLINE" : "OFFLINE",
      subtitle: systemHealth ? `Uptime: ${formatUptime(systemHealth.uptime_seconds)}` : "Backend unreachable",
      icon: Heart,
      color: "text-emerald-500",
      bg: "bg-emerald-50 border-emerald-100",
    },
    {
      title: "System Resource",
      value: isNumber(systemHealth?.cpu_percent) ? `${num(systemHealth?.cpu_percent, 1)}% CPU` : "n/a",
      subtitle: isNumber(systemHealth?.memory_usage_mb) ? `RAM: ${num(systemHealth?.memory_usage_mb)} MB` : "RAM: n/a",
      icon: Cpu,
      color: "text-indigo-500",
      bg: "bg-indigo-50 border-indigo-100",
    },
    {
      title: "Knowledge Base",
      value: systemHealth?.total_chunks !== undefined ? systemHealth.total_chunks : 0,
      subtitle: "Vector chunks indexed",
      icon: Database,
      color: "text-amber-500",
      bg: "bg-amber-50 border-amber-100",
    },
    {
      title: "Chats",
      value: systemHealth?.total_sessions !== undefined ? systemHealth.total_sessions : 0,
      subtitle: `${systemHealth?.total_messages || 0} messages`,
      icon: Layers,
      color: "text-purple-500",
      bg: "bg-purple-50 border-purple-100",
    },
    {
      title: "Total Queries",
      value: metrics?.total_queries !== undefined ? metrics.total_queries : 0,
      subtitle: systemHealth ? `Cache size: ${systemHealth.cache_size} items` : "Cache stats n/a",
      icon: MessageSquare,
      color: "text-blue-500",
      bg: "bg-blue-50 border-blue-100",
    },
    {
      title: "Avg Latency",
      value: secs(metrics?.avg_total_ms),
      subtitle: `Retrieval: ${secs(metrics?.avg_retrieval_ms)}`,
      icon: Clock,
      color: "text-rose-500",
      bg: "bg-rose-50 border-rose-100",
    },
    {
      title: `${t("evaluation")}: ${t("precision")}`,
      value: ev ? pct(ev.precision_at_k) : t("notEvaluated"),
      subtitle: ev
        ? `${t("recall")}: ${pct(ev.recall_at_k)} · ${t("evaluationInfo").replace("{n}", String(ev.n_questions)).replace("{k}", String(ev.k)).replace("{date}", new Date(ev.run_at).toLocaleDateString())}`
        : "",
      icon: Target,
      color: "text-cyan-500",
      bg: "bg-cyan-50 border-cyan-100",
    },
    {
      title: t("grounding"),
      value: pct(metrics?.avg_grounding),
      subtitle: t("groundingHint"),
      icon: ShieldCheck,
      color: "text-teal-500",
      bg: "bg-teal-50 border-teal-100",
    },
    {
      title: "Feedback Ratio",
      value: metrics?.feedback && metrics.feedback.up + metrics.feedback.down > 0 ? pct(metrics.feedback_ratio) : "n/a",
      subtitle: metrics?.feedback ? `👍 Up: ${metrics.feedback.up} / 👎 Down: ${metrics.feedback.down}` : "No feedback recorded",
      icon: ThumbsUp,
      color: "text-emerald-500",
      bg: "bg-emerald-50 border-emerald-100",
    },
  ];

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-3 xl:grid-cols-3 gap-4">
      {cards.map((c, i) => {
        const Icon = c.icon;
        return (
          <div 
            key={i} 
            className="bg-white rounded-2xl border border-surface-border shadow-sm p-4 flex items-start justify-between hover:shadow-md transition-shadow"
          >
            <div>
              <p className="text-[10px] uppercase font-bold tracking-wider text-text-muted">{c.title}</p>
              <h3 className="text-xl font-bold text-text-primary mt-1">{c.value}</h3>
              <p className="text-[11px] text-text-muted mt-0.5">{c.subtitle}</p>
            </div>
            <div className={`p-2.5 rounded-xl ${c.bg} border`}>
              <Icon size={18} className={c.color} />
            </div>
          </div>
        );
      })}
    </div>
  );
}
