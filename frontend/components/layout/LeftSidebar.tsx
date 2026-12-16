"use client";
import { useCallback, useEffect } from "react";
import { useDropzone } from "react-dropzone";
import { Plus, Sparkles, FileText, ChevronRight, ChevronLeft, Trash2, Upload, Loader2, ExternalLink } from "lucide-react";
import { useStore } from "@/lib/store";
import { getFiles } from "@/lib/api";
import { uploadDocuments } from "@/lib/upload";
import { useTranslation } from "@/lib/i18n";
import toast from "react-hot-toast";
import clsx from "clsx";

export function LeftSidebar() {
  const { t } = useTranslation();
  const {
    chats, activeChatId, createChat, setActiveChat, deleteChat,
    sources, isUploading, files, setFiles, uploadProgress,
    leftSidebarOpen, setLeftSidebarOpen, setViewingPdfFile, setDocumentPanelOpen,
  } = useStore();

  const handleViewPdf = async (e: React.MouseEvent, filename: string) => {
    e.stopPropagation();
    setViewingPdfFile({ filename, page: 1 });
    setDocumentPanelOpen(true);
  };

  // Load files on mount
  useEffect(() => {
    getFiles().then(setFiles).catch(() => {});
  }, []);

  const onDrop = useCallback(async (droppedFiles: File[]) => {
    const pdfFiles = droppedFiles.filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (!pdfFiles.length) { toast.error(t("onlyPdf")); return; }
    await uploadDocuments(pdfFiles, (name, error) =>
      error ? toast.error(`${name}: ${error}`) : toast.success(`✓ ${name}`));
  }, [t]);

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop, accept: { "application/pdf": [".pdf"] }, multiple: true, disabled: isUploading,
  });

  if (!leftSidebarOpen) {
    return (
      <button onClick={() => setLeftSidebarOpen(true)}
        className="w-8 flex-shrink-0 bg-white border-r border-surface-border flex items-center justify-center hover:bg-surface-muted transition-colors">
        <ChevronRight size={14} className="text-text-muted" />
      </button>
    );
  }

  const sharedNames = new Set(files.filter((f) => f.user_id == null).map((f) => f.filename));
  const activeUploads = Object.values(uploadProgress);

  return (
    <aside className="w-[238px] flex-shrink-0 bg-white border-r border-surface-border flex flex-col h-full">
      {/* New Chat + collapse */}
      <div className="p-3 border-b border-surface-border flex items-center gap-2">
        <button onClick={createChat}
          className="flex-1 flex items-center gap-2 px-3 py-2 rounded-lg bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors">
          <Plus size={16} /> {t("newChat")} <Sparkles size={12} className="ml-auto opacity-60" />
        </button>
        <button onClick={() => setLeftSidebarOpen(false)} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted">
          <ChevronLeft size={14} />
        </button>
      </div>

      {/* Upload progress indicators */}
      {activeUploads.length > 0 && (
        <div className="px-3 py-2 border-b border-surface-border space-y-1.5">
          {activeUploads.map(u => (
            <div key={u.filename} className="text-xs">
              <div className="flex items-center justify-between mb-0.5">
                <span className="text-text-primary truncate max-w-[140px]">{u.filename}</span>
                <span className={clsx("text-[10px] font-medium", u.state === "ready" ? "text-green-600" : u.state === "error" ? "text-red-500" : "text-cegid-blue")} title={u.error}>{u.state === "uploading" ? `${u.progress}%` : u.state}</span>
              </div>
              <div className="w-full h-1.5 bg-surface-border rounded-full overflow-hidden">
                <div className={clsx("h-full rounded-full transition-all", u.state === "error" ? "bg-red-400" : u.state === "ready" ? "bg-green-500" : "bg-cegid-blue")}
                  style={{ width: `${u.progress}%` }} />
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Chat history */}
      <div className="flex-grow overflow-y-auto">
        <div className="px-3 py-2">
          <p className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">{t("chats")}</p>
          {chats.length === 0 && <p className="text-xs text-text-muted px-2 py-1">{t("noChats")}</p>}
          <div className="space-y-0.5">
            {chats.map((chat) => (
              <div key={chat.id} className={clsx("flex items-center group rounded-md transition-colors",
                activeChatId === chat.id ? "bg-cegid-blue-pale" : "hover:bg-surface-muted")}>
                <button onClick={() => setActiveChat(chat.id)}
                  className={clsx("flex-1 text-left px-2 py-1.5 text-sm truncate",
                    activeChatId === chat.id ? "text-cegid-blue font-medium" : "text-text-secondary")}>
                  {chat.title}
                </button>
                <button onClick={() => deleteChat(chat.id)}
                  className="p-1 rounded opacity-0 group-hover:opacity-100 text-text-muted hover:text-red-500 transition-all mr-1">
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </div>

        {/* Sources / Drop zone */}
        <div className="px-3 py-2 border-t border-surface-border mt-2">
          <p className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">{t("sources")}</p>
          
          <div {...getRootProps()}
            className={clsx("border-2 border-dashed rounded-lg p-3 text-center cursor-pointer transition-colors mb-3",
              isDragActive ? "border-cegid-blue bg-cegid-blue-pale" : "border-surface-border hover:border-cegid-blue-light hover:bg-cegid-blue-bg",
              isUploading && "opacity-60 cursor-wait")}>
            <input {...getInputProps()} />
            {isUploading ? <Loader2 size={18} className="mx-auto mb-1 text-cegid-blue animate-spin" /> : <Upload size={18} className="mx-auto mb-1 text-text-muted" />}
            <p className="text-xs text-text-muted leading-tight">{isDragActive ? t("dropHere") : t("dragDropText")}</p>
          </div>

          {/* List of uploaded documents */}
          {sources.length > 0 && (
            <div className="space-y-1 max-h-[220px] overflow-y-auto pr-1">
              {sources.map((s) => (
                <div key={s.name}
                  className="flex items-center justify-between px-2 py-1.5 rounded-md text-xs hover:bg-surface-muted text-text-secondary group transition-colors">
                  <div className="flex items-center gap-1.5 min-w-0 flex-1">
                    <FileText size={13} className="text-text-muted flex-shrink-0" />
                    <span className="truncate font-medium" title={s.name}>{s.name}</span>
                    {sharedNames.has(s.name) && <span title={t("sharedHint")} className="text-[9px] px-1 rounded bg-indigo-50 text-indigo-700 flex-shrink-0">{t("shared")}</span>}
                  </div>
                  <div className="flex items-center gap-1.5 flex-shrink-0 ml-1">
                    <span className="text-[10px] text-text-muted font-mono">{s.pages}p</span>
                    <button onClick={(e) => handleViewPdf(e, s.name)}
                      title="View PDF"
                      className="p-1 rounded hover:bg-black/5 text-text-muted hover:text-cegid-blue transition-colors">
                      <ExternalLink size={11} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </aside>
  );
}
