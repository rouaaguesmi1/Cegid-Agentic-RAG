"use client";
import { useState, useEffect, useRef, useCallback } from "react";
import { useStore, type Message } from "@/lib/store";
import { apiErrorMessage, getSources, getSuggestions } from "@/lib/api";
import { isAbortError, queryWithStreaming } from "@/lib/stream";
import { useTranslation } from "@/lib/i18n";
import { MessageBubble } from "@/components/chat/MessageBubble";
import { ChatInput } from "@/components/chat/ChatInput";
import { LeftSidebar } from "@/components/layout/LeftSidebar";
import { RightPanel } from "@/components/layout/RightPanel";
import { TopNav } from "@/components/layout/TopNav";
import { SettingsModal } from "@/components/ui/SettingsModal";
import { AuthModal } from "@/components/ui/AuthModal";
import { RequireAuth } from "@/components/ui/RequireAuth";
import { HelpModal } from "@/components/ui/HelpModal";
import { ProfileModal } from "@/components/ui/ProfileModal";
import { NotesModal } from "@/components/ui/NotesModal";
import { DocumentPanel } from "@/components/panels/DocumentPanel";
import { ReportPanel } from "@/components/panels/ReportPanel";
import { MonitoringLinks } from "@/components/layout/MonitoringLinks";
import { Sparkles, MessageSquare } from "lucide-react";
import toast from "react-hot-toast";

/** How often streamed tokens are pushed to the UI. */
const STREAM_FLUSH_MS = 50;

export default function ChatPage() {
  return <RequireAuth><ChatWorkspace /></RequireAuth>;
}

function ChatWorkspace() {
  const {
    mode, autoMode,
    activeChatId, activeChat, loadUserChats, addMessage, updateMessage,
    setSources, user, documentPanelOpen, setDocumentPanelOpen
  } = useStore();

  const [isLoading, setIsLoading] = useState(false);
  const [selectedMessage, setSelectedMessage] = useState<Message | null>(null);
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [authOpen, setAuthOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notesOpen, setNotesOpen] = useState(false);
  const [reportOpen, setReportOpen] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottom = useRef(true);
  const abortRef = useRef<AbortController | null>(null);
  const { t } = useTranslation();
  const chat = activeChat();
  const lastMessage = chat?.messages[chat.messages.length - 1];

  // Init: load persisted chats and sources for logged-in user
  useEffect(() => {
    if (!user) return;
    useStore.getState().applyUserPreferences();
    loadUserChats();
    getSources().then(setSources).catch(() => {});
  }, [user?.id]);

  // Follow new text only while the reader is at the bottom; scrolling up stops it.
  useEffect(() => {
    if (stickToBottom.current) messagesEndRef.current?.scrollIntoView({ block: "end" });
  }, [chat?.messages.length, lastMessage?.content]);

  const onMessagesScroll = () => {
    const el = scrollRef.current;
    if (el) stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
  };

  const handleQuery = useCallback(async (query: string) => {
    const chatId = activeChatId;
    if (!chatId || abortRef.current) return;
    setIsLoading(true);
    setSuggestions([]);
    stickToBottom.current = true;

    addMessage(chatId, { role: "user", content: query });
    const assistantMsgId = addMessage(chatId, { role: "assistant", content: "", streaming: true });
    const controller = new AbortController();
    abortRef.current = controller;

    // Tokens arrive faster than React should re-render markdown: batch them.
    let text = "";
    let timer: ReturnType<typeof setTimeout> | null = null;
    const flush = () => {
      timer = null;
      updateMessage(chatId, assistantMsgId, { content: text });
    };
    const cancelFlush = () => { if (timer) { clearTimeout(timer); timer = null; } };

    try {
      const result = await queryWithStreaming(
        { query, mode: autoMode ? "auto" : mode, session_id: chatId },
        {
          onMeta: ({ mode: m }) => updateMessage(chatId, assistantMsgId, { mode: m as any }),
          onStatus: ({ stage }) => updateMessage(chatId, assistantMsgId, { stage }),
          onToken: (t) => {
            text += t;
            if (!timer) timer = setTimeout(flush, STREAM_FLUSH_MS);
          },
          onFallback: () => updateMessage(chatId, assistantMsgId, { stage: "waiting" }),
        },
        controller.signal,
      );
      cancelFlush();

      const done: Partial<Message> = {
        content: result.answer,
        chunks: result.chunks,
        steps: result.steps,
        mode: result.mode as any,
        latency_ms: result.latency_ms,
        request_id: result.request_id,
        language: result.language as any,
        cached: result.cached,
        output_mode: result.output_mode,
        retrieval_latency_ms: result.retrieval_latency_ms,
        generation_latency_ms: result.generation_latency_ms,
        grounding_score: result.grounding_score,
        confidence: result.confidence,
        streaming: false,
        stage: undefined,
      };
      updateMessage(chatId, assistantMsgId, done);
      setSelectedMessage({ id: assistantMsgId, role: "assistant", timestamp: Date.now(), ...done } as Message);

      try {
        const sg = await getSuggestions({ query, answer: result.answer, language: result.language });
        setSuggestions(sg.questions);
      } catch {}
    } catch (err: any) {
      cancelFlush();
      if (isAbortError(err)) {
        updateMessage(chatId, assistantMsgId, {
          content: text ? `${text}\n\n_${t("stopped")}_` : `_${t("stopped")}_`,
          streaming: false, stage: undefined, stopped: true,
        });
      } else {
        updateMessage(chatId, assistantMsgId, {
          content: `**Error:** ${apiErrorMessage(err, err?.message ?? "Unknown error. Is the backend running?")}`,
          streaming: false, stage: undefined,
        });
        toast.error("Query failed");
      }
    } finally {
      abortRef.current = null;
      setIsLoading(false);
    }
  }, [activeChatId, mode, autoMode, addMessage, updateMessage, t]);

  const stopAnswer = useCallback(() => abortRef.current?.abort(), []);

  // Stop an answer in progress when this view goes away.
  useEffect(() => () => abortRef.current?.abort(), []);

  return (
    <div className="flex flex-col h-screen overflow-hidden bg-surface-muted">
      <TopNav
        onSettingsOpen={() => setSettingsOpen(true)}
        onHelpOpen={() => setHelpOpen(true)}
        onAuthOpen={() => setAuthOpen(true)}
        onProfileOpen={() => setProfileOpen(true)}
        onDocsOpen={() => setDocumentPanelOpen(true)}
      />

      <div className="flex flex-1 overflow-hidden">
        <LeftSidebar />

        {/* Main chat area */}
        <main className="flex flex-col flex-1 min-w-0 overflow-hidden">

          {/* Chat header */}
          <div className="flex items-center justify-between px-6 py-2.5 bg-white border-b border-surface-border">
            <h2 className="text-sm font-semibold text-text-primary truncate max-w-[400px]">
              {chat?.title === "New chat" ? "Ask anything about your documents" : chat?.title}
            </h2>
            <div className="flex items-center gap-2">
              <button onClick={() => {
                if (activeChatId) {
                  import("@/lib/api").then(({ clearSession }) => clearSession(activeChatId));
                  useStore.setState((s) => ({
                    chats: s.chats.map(c => c.id === activeChatId ? { ...c, messages: [], title: "New chat", messageCount: 0 } : c),
                  }));
                  toast.success("Chat cleared");
                }
              }} className="text-xs text-text-muted hover:text-red-500 transition-colors">
                Clear chat
              </button>
            </div>
          </div>

          {/* Messages */}
          <div ref={scrollRef} onScroll={onMessagesScroll}
            className="flex-1 overflow-y-auto px-6 py-5 space-y-5"
            role="log" aria-label={t("chats")} aria-busy={isLoading}>
            {(!chat || chat.messages.length === 0) && !isLoading && (
              <WelcomeScreen onExample={handleQuery} />
            )}
            {chat?.messages.map((msg) => (
              <MessageBubble
                key={msg.id}
                message={msg}
                isLatest={msg.id === chat.messages[chat.messages.length - 1]?.id}
                onSelect={setSelectedMessage}
                isSelected={selectedMessage?.id === msg.id}
                isLoading={Boolean(msg.streaming)}
              />
            ))}
            <div ref={messagesEndRef} />
          </div>

          {/* Input */}
          <ChatInput
            onSubmit={handleQuery}
            disabled={isLoading}
            isStreaming={isLoading}
            onStop={stopAnswer}
            suggestions={suggestions}
            onSuggestion={handleQuery}
          />
        </main>

        <RightPanel activeMessage={selectedMessage} onNotesOpen={() => setNotesOpen(true)} onReportOpen={() => setReportOpen(true)} />
      </div>

      <MonitoringLinks />

      {/* Modals */}
      <SettingsModal open={settingsOpen} onClose={() => setSettingsOpen(false)} />
      <AuthModal open={authOpen} onClose={() => setAuthOpen(false)} />
      <HelpModal open={helpOpen} onClose={() => setHelpOpen(false)} />
      <ProfileModal open={profileOpen} onClose={() => setProfileOpen(false)} />
      <NotesModal open={notesOpen} onClose={() => setNotesOpen(false)} />
      <DocumentPanel open={documentPanelOpen} onClose={() => setDocumentPanelOpen(false)} />
      <ReportPanel open={reportOpen} onClose={() => setReportOpen(false)} />
    </div>
  );
}

function WelcomeScreen({ onExample }: { onExample: (q: string) => void }) {
  const examples = [
    "Explain the transfer validation process",
    "What are the prerequisites for installation?",
    "What changed in version 7.91?",
    "Rules for automatic validation",
  ];

  return (
    <div className="flex flex-col items-center justify-center py-16 px-4 text-center animate-fade-in">
      <div className="w-14 h-14 rounded-2xl bg-cegid-blue flex items-center justify-center mb-4 shadow-float">
        <Sparkles size={26} className="text-white" />
      </div>
      <h1 className="text-xl font-bold text-text-primary font-display mb-2">
        How can I help you today?
      </h1>
      <p className="text-sm text-text-muted max-w-sm mb-8">
        Ask questions about your uploaded documents. I&apos;ll find the most relevant information and explain it clearly.
      </p>
      <div className="grid grid-cols-2 gap-2 max-w-lg w-full">
        {examples.map((ex, i) => (
          <button key={i} onClick={() => onExample(ex)}
            className="text-left text-xs px-3 py-2.5 rounded-xl border border-surface-border bg-white hover:border-cegid-blue-light hover:bg-cegid-blue-bg hover:text-cegid-blue text-text-secondary transition-all shadow-sm">
            <MessageSquare size={11} className="inline mr-1.5 opacity-60" />
            {ex}
          </button>
        ))}
      </div>
    </div>
  );
}
