"use client";
import { useState, useEffect } from "react";
import { Info, ChevronDown, ChevronUp, ChevronRight, ChevronLeft, Plus, FileBarChart, BookOpen, Zap, Brain, AlignJustify, ExternalLink, BarChart3, Search, Sparkles } from "lucide-react";
import { useStore, type Mode } from "@/lib/store";
import type { Message } from "@/lib/store";
import { queryAPI, createNote, getNotes } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import { pct, secs, isNumber } from "@/lib/format";
import toast from "react-hot-toast";
import clsx from "clsx";

interface RightPanelProps {
  activeMessage: Message | null;
  onNotesOpen: () => void;
  onReportOpen?: () => void;
}

export function RightPanel({ activeMessage, onNotesOpen, onReportOpen }: RightPanelProps) {
  const { mode, setMode, autoMode, setAutoMode, notes, setNotes, user, activeChatId, rightPanelOpen, setRightPanelOpen } = useStore();
  const { t } = useTranslation();
  const [chunksOpen, setChunksOpen] = useState(false);
  const [stepsOpen, setStepsOpen] = useState(false);
  const [noteTitle, setNoteTitle] = useState("");
  const [noteContent, setNoteContent] = useState("");
  const [showNoteForm, setShowNoteForm] = useState(false);

  useEffect(() => {
    if (!user) return;
    getNotes().then((fresh) => {
      setNotes(fresh.map((n: any) => ({
        id: n.id,
        title: n.title,
        content: n.content,
        userId: n.user_id,
        chatId: n.chat_id,
        createdAt: new Date(n.created_at).getTime(),
        updatedAt: new Date(n.updated_at).getTime(),
      })));
    }).catch(() => {});
  }, [user, setNotes]);

  if (!rightPanelOpen) {
    return (
      <button onClick={() => setRightPanelOpen(true)}
        className="w-8 flex-shrink-0 bg-white border-l border-surface-border flex items-center justify-center hover:bg-surface-muted transition-colors">
        <ChevronLeft size={14} className="text-text-muted" />
      </button>
    );
  }

  const modes: { key: Mode | "auto"; label: string; sub: string; icon: React.ReactNode }[] = [
    { key: "auto", label: "Auto", sub: "Picks best mode (Cegid, Deep Think, Accurate)", icon: <Sparkles size={14} /> },
    { key: "fast", label: "Fast", sub: "Quick answers, lower accuracy", icon: <Zap size={14} /> },
    { key: "classic", label: "Accurate", sub: "Balanced speed and accuracy", icon: <AlignJustify size={14} /> },
    { key: "cegid", label: "Cegid Expert", sub: "Fine-tuned Cegid assistant", icon: <Sparkles size={14} /> },
    { key: "agentic", label: "Deep Think", sub: "Best accuracy, more time", icon: <Brain size={14} /> },
    { key: "research", label: "Research", sub: "Exhaustive multi-query search", icon: <Search size={14} /> },
    { key: "analysis", label: "Analysis", sub: "Cross-document synthesis", icon: <BookOpen size={14} /> },
  ];

  return (
    <aside className="w-[290px] flex-shrink-0 bg-white border-l border-surface-border flex flex-col h-full overflow-y-auto">
      {/* Collapse button */}
      <div className="flex items-center justify-between p-2 border-b border-surface-border">
        <span className="text-xs font-semibold text-text-muted uppercase tracking-wider px-2">Panel</span>
        <button onClick={() => setRightPanelOpen(false)} className="p-1 rounded hover:bg-surface-muted text-text-muted"><ChevronRight size={14} /></button>
      </div>

      {/* Mode selector */}
      <section className="p-4 border-b border-surface-border">
        <span className="text-sm font-semibold text-text-primary flex items-center gap-1.5 mb-3">Mode</span>
        <div className="space-y-1.5">
          {modes.map((m) => (
            <button key={m.key} onClick={() => {
              if (m.key === "auto") { setAutoMode(true); }
              else { setMode(m.key as Mode); setAutoMode(false); }
            }}
              className={clsx("w-full text-left rounded-lg px-3 py-2 border transition-all",
                (m.key === "auto" ? autoMode : mode === m.key && !autoMode) ? "border-cegid-blue bg-cegid-blue text-white" : "border-surface-border hover:border-cegid-blue-light hover:bg-cegid-blue-bg")}>
              <div className="flex items-center gap-2 mb-0.5">
                <span className={(m.key === "auto" ? autoMode : mode === m.key && !autoMode) ? "text-white" : "text-cegid-blue"}>{m.icon}</span>
                <span className={clsx("text-xs font-medium", (m.key === "auto" ? autoMode : mode === m.key && !autoMode) ? "text-white" : "text-text-primary")}>{m.label}</span>
              </div>
              <p className={clsx("text-[10px] leading-tight", (m.key === "auto" ? autoMode : mode === m.key && !autoMode) ? "text-blue-100" : "text-text-muted")}>{m.sub}</p>
            </button>
          ))}
        </div>

      </section>

      {/* Metrics & Explainability */}
      {activeMessage && (
        <section className="p-4 border-b border-surface-border">
          <p className="text-sm font-semibold text-text-primary flex items-center gap-1.5 mb-3">
            <BarChart3 size={13} className="text-cegid-blue" /> Metrics & Explainability
          </p>
          <div className="space-y-1.5 text-xs">
            <MetricRow label="Answer time" value={secs(activeMessage.latency_ms)} />
            <MetricRow label="Sources used" value={String(activeMessage.chunks?.length ?? 0)} />
            <MetricRow label="Mode used" value={activeMessage.mode ?? "—"} />
            <MetricRow label="Retrieval" value={secs(activeMessage.retrieval_latency_ms)} />
            <MetricRow label="Generation" value={secs(activeMessage.generation_latency_ms)} />
            {activeMessage.chunks && activeMessage.chunks.length > 0 && (
              <MetricRow label={t("bestMatch")} value={pct(Math.max(...activeMessage.chunks.map((c) => c.score)))} />
            )}
            {isNumber(activeMessage.grounding_score) && (
              <MetricRow label={t("grounding")} value={pct(activeMessage.grounding_score)} title={t("groundingHint")} />
            )}
            {activeMessage.confidence !== undefined && (
              <MetricRow label={t("confidence")} value={pct(activeMessage.confidence)} />
            )}
          </div>
        </section>
      )}

      {/* Sources */}
      {activeMessage?.chunks && activeMessage.chunks.length > 0 && (
        <section className="p-4 border-b border-surface-border">
          <p className="text-sm font-semibold text-text-primary mb-2">Sources</p>
          <div className="space-y-2">
            {activeMessage.chunks.slice(0, 3).map((chunk, i) => (
              <div key={i} className="flex items-center justify-between text-xs">
                <span className="text-text-secondary truncate max-w-[170px]">{chunk.source} p.{chunk.page}</span>
                <span className={clsx("font-semibold", chunk.score > 0.75 ? "text-green-600" : chunk.score > 0.5 ? "text-yellow-600" : "text-text-muted")}>
                  {(chunk.score * 100).toFixed(0)}%
                </span>
              </div>
            ))}
          </div>
          <button onClick={() => setChunksOpen(!chunksOpen)} className="text-xs text-cegid-blue hover:underline mt-2 flex items-center gap-1">
            {chunksOpen ? <ChevronUp size={10} /> : <ChevronDown size={10} />}
            {chunksOpen ? "Hide" : "View"} chunks
          </button>
          {chunksOpen && (
            <div className="mt-2 space-y-2 animate-fade-in">
              {activeMessage.chunks.map((chunk, i) => (
                <div key={i} className="p-2 rounded-lg bg-cegid-blue-bg border border-cegid-blue-pale text-[11px]">
                  <div className="flex items-center justify-between mb-1">
                    <span className="font-medium text-cegid-blue">{chunk.source} p.{chunk.page}</span>
                    <span className="text-text-muted">{(chunk.score * 100).toFixed(0)}%</span>
                  </div>
                  <p className="text-text-secondary leading-relaxed">{chunk.text}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Agent steps */}
      {activeMessage?.steps && activeMessage.steps.length > 0 && (
        <section className="p-4 border-b border-surface-border">
          <button onClick={() => setStepsOpen(!stepsOpen)} className="w-full flex items-center justify-between text-sm font-semibold text-text-primary">
            <span className="flex items-center gap-1.5"><Brain size={13} className="text-cegid-blue" /> Reasoning ({activeMessage.steps.length})</span>
            {stepsOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </button>
          {stepsOpen && (
            <div className="mt-3 space-y-2 animate-fade-in">
              {activeMessage.steps.map((s) => (
                <div key={s.step} className="border-l-2 border-cegid-blue-pale pl-3">
                  <p className="text-[10px] font-semibold text-cegid-blue uppercase">Step {s.step} · {s.action}</p>
                  <p className="text-[11px] text-text-secondary mt-0.5">{s.thought}</p>
                  {s.observation && <p className="text-[10px] text-text-muted mt-0.5">↳ {s.observation}</p>}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Notes */}
      <section className="p-4 border-b border-surface-border">
        <div className="flex items-center justify-between mb-3">
          <p className="text-sm font-semibold text-text-primary flex items-center gap-1.5"><BookOpen size={13} className="text-cegid-blue" /> Notes</p>
          <div className="flex items-center gap-2">
            <button onClick={() => setShowNoteForm(!showNoteForm)} className="text-xs text-cegid-blue hover:underline flex items-center gap-0.5"><Plus size={11} /> New</button>
            <button onClick={onNotesOpen} className="text-xs text-cegid-blue hover:underline">View all</button>
          </div>
        </div>
        {showNoteForm && (
          <div className="mb-3 space-y-2 animate-fade-in">
            <input value={noteTitle} onChange={(e) => setNoteTitle(e.target.value)} placeholder="Note title" className="w-full border border-surface-border rounded-lg px-2.5 py-1.5 text-xs focus:outline-none focus:border-cegid-blue" />
            <textarea value={noteContent} onChange={(e) => setNoteContent(e.target.value)} placeholder="Your note…" rows={3} className="w-full border border-surface-border rounded-lg px-2.5 py-1.5 text-xs focus:outline-none focus:border-cegid-blue resize-none" />
            <button onClick={async () => {
              if (!noteTitle.trim()) return;
              try {
                await createNote(noteTitle.trim(), noteContent.trim(), activeChatId ?? undefined);
                const fresh = await getNotes();
                setNotes(fresh.map(n => ({
                  id: n.id,
                  title: n.title,
                  content: n.content,
                  userId: n.user_id,
                  chatId: n.chat_id,
                  createdAt: new Date(n.created_at).getTime(),
                  updatedAt: new Date(n.updated_at).getTime(),
                })));
                setNoteTitle("");
                setNoteContent("");
                setShowNoteForm(false);
                toast.success("Note created!");
              } catch {
                toast.error("Failed to save note");
              }
            }}
              className="w-full py-1.5 rounded-lg bg-cegid-blue text-white text-xs font-medium hover:bg-cegid-blue-dark transition-colors">Save</button>
          </div>
        )}
        <div className="space-y-1.5">
          {notes.slice(0, 3).map((n) => (
            <div key={n.id} className="flex items-start gap-2 p-2 rounded-lg bg-surface-muted border border-surface-border text-xs">
              <BookOpen size={12} className="text-cegid-blue mt-0.5 flex-shrink-0" />
              <div className="flex-1 min-w-0">
                <p className="font-medium text-text-primary truncate">{n.title}</p>
                <p className="text-text-muted text-[10px] truncate">{n.content}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Reports & Summary */}
      <section className="p-4">
        <p className="text-sm font-semibold text-text-primary flex items-center gap-1.5 mb-3"><FileBarChart size={13} className="text-cegid-blue" /> Reports Workspace</p>
        <button onClick={onReportOpen}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg bg-cegid-blue text-white text-xs font-medium hover:bg-cegid-blue-dark transition-colors">
          <ExternalLink size={13} /> Open Reports & Summaries
        </button>
      </section>
    </aside>
  );
}

function MetricRow({ label, value, title }: { label: string; value: string; title?: string }) {
  return (
    <div className="flex justify-between items-center" title={title}>
      <span className="text-text-secondary">{label}</span>
      <span className="font-medium text-text-primary">{value}</span>
    </div>
  );
}
