"use client";
import { useEffect, useState } from "react";
import { getSessionsHistory, type SessionMetrics } from "@/lib/api";
import { Clock, Calendar, CheckCircle2, ChevronRight, ChevronDown, MessageSquare, Zap, HelpCircle, ThumbsUp, ThumbsDown } from "lucide-react";
import { useTranslation } from "@/lib/i18n";
import { pct, secs } from "@/lib/format";
import { SourceTrace } from "./SourceTrace";
import toast from "react-hot-toast";
import clsx from "clsx";

export function SessionLogViewer() {
  const { t } = useTranslation();
  const [sessions, setSessions] = useState<SessionMetrics[]>([]);
  const [loading, setLoading] = useState(true);
  const [expandedSession, setExpandedSession] = useState<string | null>(null);
  const [expandedQuery, setExpandedQuery] = useState<string | null>(null);

  const fetchHistory = async () => {
    setLoading(true);
    try {
      const data = await getSessionsHistory();
      setSessions(data);
    } catch {
      toast.error("Failed to load session logs");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchHistory();
  }, []);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-12 text-text-muted animate-pulse">
        <Clock className="w-8 h-8 text-cegid-blue animate-spin mb-2" />
        <span className="text-xs">Loading session telemetry logs...</span>
      </div>
    );
  }

  if (sessions.length === 0) {
    return (
      <div className="text-center py-12 text-xs text-text-muted bg-white border border-surface-border rounded-xl">
        <HelpCircle className="w-8 h-8 text-text-muted mx-auto mb-2 opacity-55" />
        <p className="font-semibold text-text-secondary">No sessions recorded yet</p>
        <p className="mt-1">Queries you perform in the system will populate here.</p>
      </div>
    );
  }

  return (
    <div className="space-y-4 animate-fade-in">
      <div className="flex justify-between items-center bg-slate-50 p-3 rounded-xl border border-surface-border">
        <span className="text-xs font-semibold text-text-secondary">Logged Sessions: {sessions.length}</span>
        <button onClick={fetchHistory} className="text-[11px] text-cegid-blue hover:underline font-medium">
          Refresh logs
        </button>
      </div>

      <div className="space-y-3 max-h-[600px] overflow-y-auto pr-1">
        {sessions.map((sess) => {
          const isSessExpanded = expandedSession === sess.session_id;
          const dateStr = new Date(sess.created_at).toLocaleString();

          return (
            <div
              key={sess.session_id}
              className={clsx(
                "bg-white border rounded-xl shadow-sm transition-all overflow-hidden",
                isSessExpanded ? "border-cegid-blue ring-1 ring-cegid-blue/10" : "border-surface-border hover:border-text-muted/30"
              )}
            >
              {/* Session Header Card */}
              <div
                onClick={() => setExpandedSession(isSessExpanded ? null : sess.session_id)}
                className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 cursor-pointer hover:bg-slate-50/50 transition-colors"
              >
                <div className="flex items-start gap-2.5">
                  <div className={clsx(
                    "p-2 rounded-lg mt-0.5",
                    isSessExpanded ? "bg-cegid-blue/10 text-cegid-blue" : "bg-slate-100 text-text-secondary"
                  )}>
                    <Calendar size={15} />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-bold text-text-primary">
                        Session: {sess.session_id.slice(0, 8)}...
                      </span>
                      <span className="text-[10px] px-2 py-0.5 bg-slate-100 text-text-muted rounded-full font-medium">
                        {sess.total_queries} {sess.total_queries === 1 ? "query" : "queries"}
                      </span>
                    </div>
                    <p className="text-[10px] text-text-muted mt-0.5 flex items-center gap-1">
                      <Clock size={10} />
                      {dateStr}
                    </p>
                  </div>
                </div>

                {/* Session Aggregates */}
                <div className="flex items-center gap-4 sm:gap-6 self-end sm:self-center">
                  <div className="text-right">
                    <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none">Latency</p>
                    <p className="text-xs font-bold text-text-primary mt-0.5">
                      {secs(sess.avg_latency_ms)}
                    </p>
                  </div>
                  <div className="text-right" title={t("groundingHint")}>
                    <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none">{t("grounding")}</p>
                    <p className="text-xs font-bold text-text-primary mt-0.5">{pct(sess.avg_grounding)}</p>
                  </div>
                  <div className="text-text-muted p-1 hover:text-text-primary transition-colors">
                    {isSessExpanded ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                  </div>
                </div>
              </div>

              {/* Session Queries Section */}
              {isSessExpanded && (
                <div className="border-t border-surface-border bg-slate-50/50 p-4 space-y-3 animate-slide-down">
                  <h4 className="text-[10px] font-bold text-text-muted uppercase tracking-wider mb-2">Session Telemetry Trace:</h4>
                  {sess.queries.map((q, idx) => {
                    const isQueryExpanded = expandedQuery === q.request_id;
                    const queryDate = new Date(q.ts).toLocaleTimeString();

                    return (
                      <div
                        key={q.request_id || idx}
                        className="bg-white border border-surface-border rounded-lg shadow-sm overflow-hidden"
                      >
                        {/* Query Header */}
                        <div
                          onClick={() => setExpandedQuery(isQueryExpanded ? null : q.request_id)}
                          className="px-3.5 py-2.5 flex items-center justify-between gap-3 cursor-pointer hover:bg-slate-50 transition-colors"
                        >
                          <div className="flex items-center gap-2 truncate">
                            <MessageSquare size={13} className="text-cegid-blue flex-shrink-0" />
                            <span className="text-xs font-medium text-text-primary truncate max-w-[300px] sm:max-w-[450px]">
                              {q.query}
                            </span>
                          </div>
                          <div className="flex items-center gap-3 flex-shrink-0">
                            <span className="text-[10px] text-text-muted">{queryDate}</span>
                            {q.feedback === "up" && <ThumbsUp size={11} className="text-green-600" />}
                            {q.feedback === "down" && <ThumbsDown size={11} className="text-red-500" />}
                            {isQueryExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
                          </div>
                        </div>

                        {/* Query Details */}
                        {isQueryExpanded && (
                          <div className="border-t border-surface-border p-4 bg-slate-50/20 text-xs space-y-4 animate-slide-down">
                            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                              <div className="bg-white border border-surface-border p-2 rounded-lg shadow-sm">
                                <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none">Model & Mode</p>
                                <p className="text-xs font-semibold text-text-primary mt-1 truncate capitalize">
                                  {q.model || "Unknown"} ({q.mode})
                                </p>
                              </div>
                              <div className="bg-white border border-surface-border p-2 rounded-lg shadow-sm">
                                <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none">Total Latency</p>
                                <p className="text-xs font-semibold text-text-primary mt-1 flex items-center gap-1">
                                  <Zap size={11} className="text-orange-400" />
                                  {secs(q.total_latency_ms)}
                                </p>
                              </div>
                              <div className="bg-white border border-surface-border p-2 rounded-lg shadow-sm">
                                <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none">Tokens Used</p>
                                <p className="text-xs font-semibold text-text-primary mt-1">
                                  {q.tokens_total || "N/A"}
                                </p>
                              </div>
                              <div className="bg-white border border-surface-border p-2 rounded-lg shadow-sm">
                                <p className="text-[9px] uppercase tracking-wider text-text-muted leading-none" title={t("groundingHint")}>{t("grounding")}</p>
                                <p className="text-xs font-bold text-text-primary mt-1">{pct(q.grounding)}</p>
                              </div>
                            </div>

                            {/* Response snippet */}
                            <div className="bg-white border border-surface-border rounded-lg p-3 shadow-sm">
                              <p className="text-[9px] font-bold text-text-muted uppercase tracking-wider mb-1 flex items-center gap-1">
                                <CheckCircle2 size={11} className="text-green-600" /> System Answer Snippet:
                              </p>
                              <p className="text-text-secondary leading-relaxed font-sans">{q.answer_snippet || "No snippet recorded"}</p>
                            </div>

                            {/* Attribution mapping */}
                            {(q.explainability_trace ?? q.retrieval_logs)?.length > 0 && (
                              <div className="bg-white border border-surface-border rounded-lg p-3 shadow-sm space-y-2">
                                <p className="text-[9px] font-bold text-text-muted uppercase tracking-wider">{t("explainability")}</p>
                                <SourceTrace requestId={q.request_id} query={q.query} trace={q.explainability_trace ?? q.retrieval_logs} />
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
