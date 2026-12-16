"use client";
import { useState, useRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { ThumbsUp, ThumbsDown, Copy, Check, Sparkles, User, ExternalLink, Volume2, PanelRight } from "lucide-react";
import { useStore, type Message } from "@/lib/store";
import { submitFeedback, textToSpeech } from "@/lib/api";
import { ImageStrip } from "./ImageStrip";
import { useTranslation } from "@/lib/i18n";
import toast from "react-hot-toast";
import clsx from "clsx";

interface MessageBubbleProps {
  message: Message;
  isLatest: boolean;
  onSelect: (msg: Message) => void;
  isSelected: boolean;
  isLoading?: boolean;
}

export function MessageBubble({ message, isLatest, onSelect, isSelected, isLoading }: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);
  const [feedbackGiven, setFeedbackGiven] = useState<"up" | "down" | null>(null);
  const [isPlayingTTS, setIsPlayingTTS] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const { t } = useTranslation();

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleFeedback = async (rating: "up" | "down") => {
    if (feedbackGiven) return;
    setFeedbackGiven(rating);
    try {
      await submitFeedback({
        request_id: message.request_id ?? "unknown",
        query: "",
        response: message.content,
        rating,
        chunks: message.chunks ?? [],
      });
      toast.success(rating === "up" ? "Thanks for the feedback! 👍" : "Feedback noted 👎");
    } catch { toast.error("Could not submit feedback"); }
  };

  const handlePlayTTS = async () => {
    if (isPlayingTTS) {
      if (audioRef.current) {
        audioRef.current.pause();
        setIsPlayingTTS(false);
      }
      return;
    }
    setIsPlayingTTS(true);
    try {
      const blob = await textToSpeech(message.content);
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onended = () => { setIsPlayingTTS(false); URL.revokeObjectURL(url); };
      await audio.play();
    } catch (e) {
      toast.error("Failed to play audio");
      setIsPlayingTTS(false);
    }
  };

  // User message
  if (message.role === "user") {
    return (
      <div className="flex justify-end gap-3 animate-slide-up">
        <div className="max-w-[72%] bg-cegid-blue text-white rounded-2xl rounded-tr-sm px-4 py-3 shadow-sm">
          <p className="text-sm leading-relaxed">{message.content}</p>
        </div>
        <div className="w-8 h-8 rounded-full bg-surface-border flex items-center justify-center flex-shrink-0 mt-1">
          <User size={15} className="text-text-muted" />
        </div>
      </div>
    );
  }

  // Feedback, sources and images only once the answer is complete.
  const showFeedback = !isLoading && !message.stopped && message.content && message.content.length > 0;
  const stageText = {
    retrieving: t("stageRetrieving"),
    searching:  t("stageSearching"),
    generating: t("stageGenerating"),
  }[message.stage ?? ""] ?? t("stageWaiting");

  return (
    <div className={clsx("flex gap-3 animate-slide-up cursor-pointer rounded-xl transition-colors", isSelected && "bg-cegid-blue-bg")}
      onClick={() => !isLoading && onSelect(message)}>
      <div className="w-8 h-8 rounded-full bg-cegid-blue flex items-center justify-center flex-shrink-0 mt-1 shadow-sm" aria-hidden="true">
        <Sparkles size={14} className="text-white" />
      </div>
      <div className="flex-1 min-w-0">
        <div className="bg-white rounded-2xl rounded-tl-sm border border-surface-border shadow-card px-5 py-4">
          {/* Announced to screen readers; the streamed text itself is not, to avoid a flood. */}
          <p className="sr-only" role="status" aria-live="polite">{isLoading ? stageText : ""}</p>
          {isLoading && !message.content && (
            <div className="flex items-center gap-3" aria-hidden="true">
              <div className="typing-dots"><span /><span /><span /></div>
              <span className="text-xs text-text-muted">{stageText}</span>
            </div>
          )}
          {message.mode && !isLoading && (
            <div className="flex items-center gap-2 mb-3">
              <span className="text-[10px] font-semibold text-cegid-blue uppercase tracking-wider">{t("answerLabel")}</span>
              {message.cached && <span className="text-[10px] bg-surface-muted text-text-muted px-1.5 py-0.5 rounded-full">cached</span>}
              {message.mode === "agentic" && <span className="text-[10px] bg-cegid-blue-pale text-cegid-blue px-1.5 py-0.5 rounded-full font-medium">🧠 Deep Think</span>}
              {message.mode === "cegid" && <span className="text-[10px] bg-indigo-100 text-indigo-700 px-1.5 py-0.5 rounded-full font-medium">🎯 Cegid Expert Model</span>}
              {message.output_mode === "report" && <span className="text-[10px] bg-green-100 text-green-700 px-1.5 py-0.5 rounded-full font-medium">📄 Report</span>}
              {message.output_mode === "summary" && <span className="text-[10px] bg-yellow-100 text-yellow-700 px-1.5 py-0.5 rounded-full font-medium">📋 Summary</span>}
            </div>
          )}
          {message.content && (
            <div className="answer-content">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
              {isLoading && <span className="stream-caret" aria-hidden="true" />}
            </div>
          )}
          {isLoading && message.content && (
            <p className="mt-2 text-[11px] text-text-muted" aria-hidden="true">{stageText}</p>
          )}
          {!isLoading && message.chunks && message.chunks.length > 0 && (
            <div className="mt-4 pt-3 border-t border-surface-border">
              <p className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">Sources used</p>
              <div className="flex flex-wrap gap-2">
                {message.chunks.slice(0, 4).map((chunk, i) => (
                  <button key={i} aria-label={`${t("openSource")}: ${chunk.source}${chunk.page ? `, p.${chunk.page}` : ""}`}
                    onClick={(e) => {
                      e.stopPropagation();
                      useStore.getState().setViewingPdfFile({ filename: chunk.source, page: Number(chunk.page) || 1 });
                      useStore.getState().setDocumentPanelOpen(true);
                    }}
                    className="inline-flex items-center gap-1 text-[11px] bg-cegid-blue-bg border border-cegid-blue-pale text-cegid-blue px-2.5 py-1 rounded-full hover:bg-cegid-blue-pale transition-all">
                    {chunk.source.replace(/\.pdf$/i, "")}
                    {chunk.page && ` › p.${chunk.page}`}
                    <ExternalLink size={9} className="opacity-60" aria-hidden="true" />
                  </button>
                ))}
              </div>
              {/* Image thumbnails from source PDFs */}
              {!isLoading && <ImageStrip chunks={message.chunks} />}
            </div>
          )}
        </div>

        {/* Feedback bar — ONLY shows after generation is complete */}
        {showFeedback && (
          <div className="flex items-center gap-3 mt-2 px-1">
            <span className="text-[11px] text-text-muted">{t("helpful")}</span>
            <button onClick={(e) => { e.stopPropagation(); handleFeedback("up"); }} disabled={!!feedbackGiven}
              aria-label={t("rateUp")} aria-pressed={feedbackGiven === "up"}
              className={clsx("p-1 rounded transition-colors", feedbackGiven === "up" ? "text-green-600" : "text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg")}>
              <ThumbsUp size={14} />
            </button>
            <button onClick={(e) => { e.stopPropagation(); handleFeedback("down"); }} disabled={!!feedbackGiven}
              aria-label={t("rateDown")} aria-pressed={feedbackGiven === "down"}
              className={clsx("p-1 rounded transition-colors", feedbackGiven === "down" ? "text-red-500" : "text-text-muted hover:text-red-500 hover:bg-red-50")}>
              <ThumbsDown size={14} />
            </button>
            <button onClick={(e) => { e.stopPropagation(); handlePlayTTS(); }}
              aria-label={t("readAloud")} aria-pressed={isPlayingTTS}
              className={clsx("p-1 rounded transition-colors", isPlayingTTS ? "text-cegid-blue animate-pulse bg-cegid-blue-bg" : "text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg")}>
              <Volume2 size={14} />
            </button>
            <button onClick={(e) => { e.stopPropagation(); onSelect(message); }}
              aria-label={t("metrics")} aria-pressed={isSelected}
              className="p-1 rounded text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg transition-colors ml-auto">
              <PanelRight size={14} aria-hidden="true" />
            </button>
            <button onClick={(e) => { e.stopPropagation(); handleCopy(); }} aria-label={t("copy")}
              className="p-1 rounded text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg transition-colors">
              {copied ? <Check size={14} className="text-green-600" /> : <Copy size={14} />}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
