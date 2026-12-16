"use client";
import { useState, useEffect } from "react";
import { useDialog } from "@/lib/useDialog";
import { FileText, Trash2, Eye, Download, X, HardDrive, Loader2 } from "lucide-react";
import { useStore } from "@/lib/store";
import { apiErrorMessage, getFiles, deleteFile, fetchPdfBlobUrl, downloadAuthenticatedPdf } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import toast from "react-hot-toast";
import clsx from "clsx";

interface DocumentPanelProps { open: boolean; onClose: () => void; }

export function DocumentPanel({ open, onClose }: DocumentPanelProps) {
  const { files, setFiles, viewingPdfFile, setViewingPdfFile, setDocumentPanelOpen } = useStore();
  const { t: tr } = useTranslation();
  const [loading, setLoading] = useState(false);
  const [viewingPdf, setViewingPdf] = useState<string|null>(null);
  const [pdfTabs, setPdfTabs] = useState<string[]>([]);
  const [pdfPage, setPdfPage] = useState<number | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState<string | null>(null);

  // Load PDF via authenticated blob URL (iframe cannot send auth headers)
  useEffect(() => {
    if (!viewingPdf) {
      setPdfBlobUrl(null);
      return;
    }
    let revoked = false;
    let blobUrl: string | null = null;
    fetchPdfBlobUrl(viewingPdf)
      .then((url) => {
        if (revoked) { URL.revokeObjectURL(url); return; }
        blobUrl = url;
        setPdfBlobUrl(url);
      })
      .catch(() => {
        toast.error("Failed to load PDF");
        setPdfBlobUrl(null);
      });
    return () => {
      revoked = true;
      if (blobUrl) URL.revokeObjectURL(blobUrl);
    };
  }, [viewingPdf]);

  // Monitor store for viewingPdfFile changes from other components (MessageBubble)
  useEffect(() => {
    if (viewingPdfFile) {
      const { filename, page } = viewingPdfFile;
      if (!pdfTabs.includes(filename)) {
        setPdfTabs(prev => [...prev, filename]);
      }
      setViewingPdf(filename);
      setPdfPage(page || 1);
    }
  }, [viewingPdfFile]);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    getFiles().then(setFiles).catch(()=>{}).finally(()=>setLoading(false));
  }, [open]);

  // Same as handleClose below (declared after the early return).
  const dialogRef = useDialog(open, () => { setViewingPdfFile(null); setDocumentPanelOpen(false); onClose(); });

  if (!open) return null;

  const handleDelete = async (filename: string) => {
    if (!confirm(`Delete "${filename}"? This removes the file and all its indexed chunks.`)) return;
    try {
      await deleteFile(filename);
      setFiles(files.filter(f=>f.filename!==filename));
      setPdfTabs(pdfTabs.filter(t=>t!==filename));
      if (viewingPdf===filename) setViewingPdf(pdfTabs.filter(t=>t!==filename)[0]??null);
      toast.success(`Deleted ${filename}`);
    } catch (err: any) {
      toast.error(err?.response?.status === 403 ? tr("deleteForbidden") : apiErrorMessage(err, tr("deleteFailed")));
    }
  };

  const handleOpen = (filename: string) => {
    if (!pdfTabs.includes(filename)) setPdfTabs([...pdfTabs, filename]);
    setViewingPdf(filename);
    setPdfPage(null); // Reset page on manual open
    setViewingPdfFile({ filename, page: 1 });
  };

  const closeTab = (filename: string) => {
    const newTabs = pdfTabs.filter(t=>t!==filename);
    setPdfTabs(newTabs);
    if (viewingPdf===filename) {
      const next = newTabs[newTabs.length-1]??null;
      setViewingPdf(next);
      setViewingPdfFile(next ? { filename: next, page: 1 } : null);
    }
  };

  const formatSize = (bytes: number) => {
    if (bytes<1024) return `${bytes} B`;
    if (bytes<1048576) return `${(bytes/1024).toFixed(1)} KB`;
    return `${(bytes/1048576).toFixed(1)} MB`;
  };

  const handleClose = () => {
    setViewingPdfFile(null);
    setDocumentPanelOpen(false);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={handleClose}/>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="documentpanel-title" className="relative bg-white rounded-2xl shadow-float w-[90vw] max-w-[1000px] h-[80vh] overflow-hidden animate-slide-up flex flex-col">
        <div className="flex items-center justify-between p-4 border-b border-surface-border">
          <h2 id="documentpanel-title" className="text-base font-bold text-text-primary font-display flex items-center gap-2"><HardDrive size={18} className="text-cegid-blue"/> Document Manager</h2>
          <button type="button" aria-label="Close" onClick={handleClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted"><X aria-hidden="true" size={16}/></button>
        </div>
        <div className="flex flex-1 overflow-hidden">
          {/* File list */}
          <div className="w-[320px] border-r border-surface-border overflow-y-auto flex-shrink-0">
            <div className="p-3">
              <p className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2 font-display">Documents ({files.length})</p>
              {loading && <div className="flex items-center justify-center py-8"><Loader2 className="animate-spin text-cegid-blue" size={20}/></div>}
              {!loading && files.length===0 && <p className="text-xs text-text-muted text-center py-8">No files uploaded yet</p>}
              <div className="space-y-1">
                {files.map(f=>(
                  <div key={f.filename} className={clsx("p-3 rounded-lg border transition-colors cursor-pointer",viewingPdf===f.filename?"border-cegid-blue bg-cegid-blue-bg":"border-surface-border hover:border-cegid-blue-light hover:bg-surface-muted")} onClick={()=>handleOpen(f.filename)}>
                    <div className="flex items-start gap-2">
                      <FileText size={16} className="text-cegid-blue mt-0.5 flex-shrink-0"/>
                      <div className="flex-1 min-w-0">
                        <p className="text-xs font-semibold text-text-primary truncate">{f.filename}</p>
                        <div className="flex items-center gap-2 mt-1 text-[10px] text-text-muted">
                          <span>{formatSize(f.size_bytes)}</span>
                          <span>•</span>
                          <span>{f.chunks} chunks</span>
                          <span>•</span>
                          <span>{f.pages} pages</span>
                        </div>
                        <div className="flex items-center gap-2 mt-1">
                          <span className={clsx("text-[10px] px-1.5 py-0.5 rounded-full font-medium",f.state==="ready"?"bg-green-100 text-green-700":"bg-yellow-100 text-yellow-700")}>{f.state}</span>
                          {f.user_id == null && <span title={tr("sharedHint")} className="text-[10px] px-1.5 py-0.5 rounded-full bg-indigo-50 text-indigo-700 font-medium">{tr("shared")}</span>}
                          {f.tables>0 && <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-blue-50 text-blue-600">{f.tables} tables</span>}
                        </div>
                        <p className="text-[10px] text-text-muted mt-1">Ingested {new Date(f.ingested_at).toLocaleDateString()}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-1 mt-2">
                      <button onClick={(e)=>{e.stopPropagation();handleOpen(f.filename)}} className="text-[10px] px-2 py-1 rounded bg-cegid-blue-bg text-cegid-blue hover:bg-cegid-blue-pale transition-colors flex items-center gap-1"><Eye size={10}/> View</button>
                      <a href="#" onClick={(e)=>{e.stopPropagation(); downloadAuthenticatedPdf(`/files/${encodeURIComponent(f.filename)}/download`, f.filename).catch(()=>toast.error("Download failed"));}} className="text-[10px] px-2 py-1 rounded bg-surface-muted text-text-secondary hover:bg-surface-border transition-colors flex items-center gap-1"><Download size={10}/> Download</a>
                      <button onClick={(e)=>{e.stopPropagation();handleDelete(f.filename)}} className="text-[10px] px-2 py-1 rounded text-red-500 hover:bg-red-50 transition-colors flex items-center gap-1 ml-auto"><Trash2 size={10}/> Delete</button>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
          {/* PDF Viewer */}
          <div className="flex-1 flex flex-col overflow-hidden bg-surface-muted">
            {pdfTabs.length>0 && (
              <div className="flex border-b border-surface-border bg-white overflow-x-auto">
                {pdfTabs.map(t=>(
                  <div key={t} className={clsx("flex items-center gap-1.5 px-3 py-2 text-xs border-r border-surface-border cursor-pointer min-w-0",viewingPdf===t?"bg-white text-cegid-blue font-medium":"bg-surface-muted text-text-muted hover:bg-white")} onClick={()=>{setViewingPdf(t); setViewingPdfFile({ filename: t, page: 1 });}}>
                    <FileText size={11}/>
                    <span className="truncate max-w-[120px]">{t}</span>
                    <button onClick={(e)=>{e.stopPropagation();closeTab(t)}} className="p-0.5 rounded hover:bg-surface-border ml-1"><X size={10}/></button>
                  </div>
                ))}
              </div>
            )}
            <div className="flex-1 overflow-hidden">
              {viewingPdf ? (
                pdfBlobUrl ? (
                  <iframe src={pdfBlobUrl + (pdfPage ? `#page=${pdfPage}` : "")} className="w-full h-full border-0" title={viewingPdf}/>
                ) : (
                  <div className="flex items-center justify-center h-full"><Loader2 className="animate-spin text-cegid-blue" size={24}/></div>
                )
              ) : (
                <div className="flex items-center justify-center h-full text-text-muted text-sm">
                  <div className="text-center">
                    <FileText size={40} className="mx-auto mb-3 opacity-30"/>
                    <p>Select a file to view</p>
                    <p className="text-xs mt-1">Click on any file in the list</p>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
