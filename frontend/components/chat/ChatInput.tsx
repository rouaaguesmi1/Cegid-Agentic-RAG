"use client";
import { useState, useRef, useEffect, useCallback, KeyboardEvent } from "react";
import { Send, Mic, MicOff, Loader2, Square } from "lucide-react";
import { useDropzone } from "react-dropzone";
import { useStore } from "@/lib/store";
import { uploadDocuments } from "@/lib/upload";
import { useTranslation } from "@/lib/i18n";
import toast from "react-hot-toast";
import clsx from "clsx";

interface ChatInputProps {
  onSubmit: (query: string) => void;
  disabled: boolean;
  /** An answer is being generated: show a Stop button instead of Send. */
  isStreaming?: boolean;
  onStop?: () => void;
  suggestions?: string[];
  onSuggestion?: (q: string) => void;
  placeholder?: string;
}

export function ChatInput({ onSubmit, disabled, isStreaming = false, onStop, suggestions = [], onSuggestion, placeholder }: ChatInputProps) {
  const { uploadProgress } = useStore();
  const { t } = useTranslation();
  const [value, setValue] = useState("");
  const [isRecording, setIsRecording] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const recognitionRef = useRef<any>(null);

  const ingestionBlocked = Object.values(uploadProgress).some(s => s.state === "uploading" || s.state === "processing");
  const isDisabled = disabled || ingestionBlocked;

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = Math.min(el.scrollHeight, 140) + "px";
  }, [value]);

  const handleSubmit = () => {
    const q = value.trim();
    if (!q || isDisabled) return;
    onSubmit(q);
    setValue("");
    if (textareaRef.current) textareaRef.current.style.height = "auto";
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); handleSubmit(); }
    if (e.key === "Escape" && isStreaming) { e.preventDefault(); onStop?.(); }
  };

  const toggleVoice = async () => {
    if (isRecording) {
      if (recognitionRef.current && typeof recognitionRef.current.stop === 'function') {
        recognitionRef.current.stop();
      }
      setIsRecording(false);
      return;
    }
    
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mediaRecorder = new MediaRecorder(stream);
      const audioChunks: BlobPart[] = [];

      mediaRecorder.ondataavailable = (event) => {
        audioChunks.push(event.data);
      };

      mediaRecorder.onstop = async () => {
        const audioBlob = new Blob(audioChunks, { type: 'audio/webm' });
        
        try {
          toast.loading("Transcribing...", { id: "stt" });
          const { speechToText } = await import("@/lib/api");
          const data = await speechToText(audioBlob, "recording.webm");
          setValue((prev) => (prev ? prev + " " + data.text : data.text));
          toast.success("Transcribed!", { id: "stt" });
        } catch (e) {
          toast.error("Failed to transcribe audio", { id: "stt" });
        } finally {
          stream.getTracks().forEach(track => track.stop());
        }
      };

      mediaRecorder.start();
      recognitionRef.current = mediaRecorder;
      setIsRecording(true);
    } catch (e) {
      toast.error("Microphone access denied or not available");
    }
  };

  const onDrop = useCallback(async (files: File[]) => {
    const pdfs = files.filter(f => f.name.toLowerCase().endsWith(".pdf"));
    if (!pdfs.length) { toast.error(t("onlyPdf")); return; }
    await uploadDocuments(pdfs, (name, error) =>
      error ? toast.error(`${name}: ${error}`) : toast.success(`✓ ${name}`));
  }, [t]);

  const { getRootProps, getInputProps, open: openFilePicker } = useDropzone({
    onDrop, accept: { "application/pdf": [".pdf"] }, noClick: true, noKeyboard: true,
  });

  return (
    <div className="border-t border-surface-border bg-white px-4 py-3" {...getRootProps()}>
      <input {...getInputProps()} />

      {/* Ingestion blocking notice */}
      {ingestionBlocked && (
        <div role="status" className="flex items-center gap-2 mb-2 px-3 py-2 bg-yellow-50 border border-yellow-200 rounded-lg text-xs text-yellow-800">
          <Loader2 size={14} className="animate-spin" aria-hidden="true" /> {t("processing")}
        </div>
      )}

      {/* Suggestions */}
      {suggestions.length > 0 && (
        <div className="flex flex-wrap gap-2 mb-3">
          {suggestions.map((s, i) => (
            <button key={i} onClick={() => onSuggestion?.(s)}
              className="text-xs px-3 py-1.5 rounded-full border border-surface-border bg-surface-muted hover:border-cegid-blue-light hover:bg-cegid-blue-bg hover:text-cegid-blue text-text-secondary transition-colors">
              {s}
            </button>
          ))}
        </div>
      )}

      {/* Input */}
      <div className={clsx("flex items-end gap-2 rounded-xl border bg-white px-3 py-2 transition-colors",
        ingestionBlocked ? "border-surface-border opacity-60" : "border-surface-border focus-within:border-cegid-blue focus-within:shadow-panel")}>

        <label htmlFor="chat-question" className="sr-only">{t("questionLabel")}</label>
        {/* Stays editable while an answer streams, so the next question can be typed. */}
        <textarea id="chat-question" ref={textareaRef} value={value} onChange={(e) => setValue(e.target.value)} onKeyDown={handleKeyDown}
          disabled={ingestionBlocked}
          placeholder={ingestionBlocked ? t("processing") : placeholder ?? t("askPlaceholder")}
          rows={1} className="flex-1 resize-none bg-transparent text-sm text-text-primary placeholder-text-muted focus:outline-none leading-relaxed min-h-[24px] py-1" style={{ maxHeight: 140 }} />

        {/* Mic */}
        <button type="button" onClick={toggleVoice} disabled={isStreaming}
          aria-label={isRecording ? t("stopRecording") : t("startRecording")} aria-pressed={isRecording}
          className={clsx("p-1.5 rounded-lg transition-colors flex-shrink-0 mb-0.5",
            isRecording ? "text-red-500 bg-red-50 animate-pulse" : "text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg")}>
          {isRecording ? <MicOff size={17} aria-hidden="true" /> : <Mic size={17} aria-hidden="true" />}
        </button>

        {isStreaming ? (
          <button type="button" onClick={onStop} aria-label={t("stopGenerating")} title={`${t("stop")} (Esc)`}
            className="p-2 rounded-xl flex-shrink-0 mb-0.5 bg-cegid-blue text-white hover:bg-cegid-blue-dark shadow-sm transition-all">
            <Square size={14} fill="currentColor" aria-hidden="true" />
          </button>
        ) : (
          <button type="button" onClick={handleSubmit} disabled={!value.trim() || isDisabled} aria-label={t("send")}
            className={clsx("p-2 rounded-xl transition-all flex-shrink-0 mb-0.5",
              value.trim() && !isDisabled ? "bg-cegid-blue text-white hover:bg-cegid-blue-dark shadow-sm" : "bg-surface-border text-text-muted cursor-not-allowed")}>
            <Send size={16} aria-hidden="true" />
          </button>
        )}
      </div>

      <p className="text-[10px] text-text-muted text-center mt-2">AI can make mistakes. Verify important information.</p>
    </div>
  );
}
