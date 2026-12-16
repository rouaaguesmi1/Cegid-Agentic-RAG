"use client";
import { useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage, explainWithLime, type LimeExplanation, type SourceTraceEntry } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import { pct } from "@/lib/format";
import clsx from "clsx";

interface SourceTraceProps { requestId: string; query: string; trace: SourceTraceEntry[]; }

/** Retrieved sources of one query, each with an on-demand LIME explanation. */
export function SourceTrace({ requestId, query, trace }: SourceTraceProps) {
  return (
    <div className="space-y-2">
      {trace.map((entry, i) => <SourceRow key={i} requestId={requestId} query={query} entry={entry} />)}
    </div>
  );
}

function SourceRow({ requestId, query, entry }: { requestId: string; query: string; entry: SourceTraceEntry }) {
  const { t } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<LimeExplanation | null>(null);
  const [error, setError] = useState<string | null>(null);

  const explain = async () => {
    setLoading(true); setError(null);
    try { setResult(await explainWithLime(requestId, query, entry.snippet)); }
    catch (err) { setError(apiErrorMessage(err, t("explainFailed"))); }
    finally { setLoading(false); }
  };

  const words = [...(result?.attributions ?? [])].sort((a, b) => Math.abs(b.weight) - Math.abs(a.weight));
  const maxWeight = Math.max(...words.map((w) => Math.abs(w.weight)), 1e-9);

  return (
    <div className="bg-surface-muted p-2.5 rounded-lg text-xs space-y-1.5">
      <div className="flex justify-between items-center gap-2">
        <span className="font-medium text-text-secondary truncate">{entry.source || "—"}</span>
        <span className="text-text-muted flex-shrink-0">{t("relevanceScore")}: {pct(entry.score)}</span>
      </div>
      <p className="text-[10px] text-text-muted">{entry.snippet}</p>
      {!result && entry.snippet && (
        <button onClick={explain} disabled={loading}
          className="text-[11px] text-cegid-blue hover:underline disabled:opacity-60 flex items-center gap-1">
          {loading && <Loader2 size={11} className="animate-spin" />}
          {loading ? t("explaining") : t("explainLime")}
        </button>
      )}
      {error && <p className="text-[11px] text-red-600">{error}</p>}
      {result && (
        <div className="space-y-1 pt-1">
          <p className="text-[10px] text-text-muted">{t("limeHint")}</p>
          {words.map((w, i) => (
            <div key={i} className="flex items-center gap-2">
              <span className="w-24 truncate text-text-secondary">{w.word}</span>
              <div className="flex-1 h-1.5 bg-surface-border rounded-full overflow-hidden">
                <div className={clsx("h-full", w.weight >= 0 ? "bg-green-500" : "bg-red-400")}
                  style={{ width: `${(Math.abs(w.weight) / maxWeight) * 100}%` }} />
              </div>
              <span className="w-14 text-right font-mono text-[10px] text-text-muted">{w.weight.toFixed(3)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
