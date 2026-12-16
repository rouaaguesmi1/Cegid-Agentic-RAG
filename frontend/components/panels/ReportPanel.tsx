"use client";
import { useState, useEffect } from "react";
import { useDialog } from "@/lib/useDialog";
import { X, FileBarChart, ExternalLink, Loader2, Download, History, BookOpen, FileText } from "lucide-react";
import { useStore } from "@/lib/store";
import { queryAPI, getReports, downloadAuthenticatedPdf, type ReportData } from "@/lib/api";
import toast from "react-hot-toast";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

interface ReportPanelProps { open: boolean; onClose: () => void; }

export function ReportPanel({ open, onClose }: ReportPanelProps) {
  const { activeChatId, activeSource, user } = useStore();
  const [loading, setLoading] = useState(false);
  const [reportContent, setReportContent] = useState("");
  const [reportType, setReportType] = useState<"summary" | "report" | null>(null);
  const [activeReport, setActiveReport] = useState<ReportData | null>(null);
  const [reportsHistory, setReportsHistory] = useState<ReportData[]>([]);

  const fetchHistory = async () => {
    if (!user) return;
    try {
      const history = await getReports(activeChatId ?? undefined);
      setReportsHistory(history);
    } catch (err) {
      console.error("Failed to load report history", err);
    }
  };

  useEffect(() => {
    if (open && user) {
      fetchHistory();
    }
  }, [open, user, activeChatId]);

  const dialogRef = useDialog(open, onClose);

  if (!open) return null;

  const handleGenerate = async (type: "summary" | "report") => {
    setLoading(true); 
    setReportContent("");
    setReportType(type);
    setActiveReport(null);
    try {
      const userMsg = useStore.getState().activeChat()?.messages.find(m => m.role === "user");
      const r = await queryAPI({ 
        query: userMsg?.content ?? (type === "summary" ? "Summarize" : "Generate report"), 
        mode: "classic", 
        session_id: activeChatId ?? "",
        source_filter: activeSource ?? undefined, 
        output_mode: type 
      });
      setReportContent(r.answer);
      toast.success(`${type === "summary" ? "Summary" : "Report"} generated!`);
      // Reload history to catch the newly created report
      await fetchHistory();
    } catch { 
      toast.error("Generation failed"); 
    } finally { 
      setLoading(false); 
    }
  };

  const selectReport = (report: ReportData) => {
    setActiveReport(report);
    setReportContent(report.content);
    setReportType(report.type);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose}/>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="reportpanel-title" className="relative bg-white rounded-2xl shadow-float w-[90vw] max-w-[1200px] h-[85vh] overflow-hidden animate-slide-up flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-4 border-b border-surface-border">
          <h2 id="reportpanel-title" className="text-base font-bold text-text-primary font-display flex items-center gap-2">
            <FileBarChart size={18} className="text-cegid-blue"/> Reports & Summaries Workspace
          </h2>
          <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted"><X aria-hidden="true" size={16}/></button>
        </div>
        
        <div className="flex flex-1 overflow-hidden">
          {/* Controls & History Sidebar */}
          <div className="w-[320px] border-r border-surface-border overflow-y-auto flex-shrink-0 p-4 bg-surface-muted flex flex-col">
             <p className="text-xs font-bold text-text-muted uppercase tracking-wider mb-3">Generation Options</p>
             <div className="space-y-2 mb-6">
               <button onClick={() => handleGenerate("summary")} disabled={loading}
                 className="w-full flex items-center gap-2 px-3.5 py-3 rounded-xl border border-surface-border bg-white hover:border-cegid-blue-light hover:bg-cegid-blue-bg text-sm text-text-primary transition-all disabled:opacity-50 font-semibold shadow-sm">
                 {loading && reportType === "summary" ? <Loader2 size={16} className="text-cegid-blue animate-spin" /> : <FileText size={16} className="text-cegid-blue" />}
                 {loading && reportType === "summary" ? "Summarizing…" : "Generate Summary"}
               </button>
               <button onClick={() => handleGenerate("report")} disabled={loading}
                 className="w-full flex items-center gap-2 px-3.5 py-3 rounded-xl border border-surface-border bg-white hover:border-cegid-blue-light hover:bg-cegid-blue-bg text-sm text-text-primary transition-all disabled:opacity-50 font-semibold shadow-sm">
                 {loading && reportType === "report" ? <Loader2 size={16} className="text-cegid-blue animate-spin" /> : <FileBarChart size={16} className="text-cegid-blue" />}
                 {loading && reportType === "report" ? "Generating…" : "Generate Full Report"}
               </button>
             </div>
             
             {/* History list */}
             <div className="flex-1 flex flex-col min-h-0">
               <p className="text-xs font-bold text-text-muted uppercase tracking-wider mb-2 flex items-center gap-1.5"><History size={13}/> History</p>
               <div className="flex-grow overflow-y-auto space-y-1.5 pr-1">
                 {reportsHistory.length === 0 ? (
                   <p className="text-xs text-text-muted text-center py-6">No reports compiled yet.</p>
                 ) : (
                   reportsHistory.map((rep) => (
                     <div key={rep.id} onClick={() => selectReport(rep)}
                       className={`p-3 rounded-xl border cursor-pointer transition-all ${
                         activeReport?.id === rep.id 
                           ? "border-cegid-blue bg-cegid-blue-bg text-cegid-blue" 
                           : "border-surface-border bg-white hover:border-cegid-blue-light text-text-primary"
                       }`}>
                       <div className="flex items-start gap-2">
                         <BookOpen size={14} className="mt-0.5 flex-shrink-0 text-cegid-blue"/>
                         <div className="flex-1 min-w-0">
                           <p className="text-xs font-semibold truncate leading-normal">{rep.title}</p>
                           <div className="flex items-center gap-1.5 mt-1 text-[10px] text-text-muted font-medium">
                             <span className="uppercase">{rep.type}</span>
                             <span>•</span>
                             <span>v{rep.version}</span>
                             <span>•</span>
                             <span>{new Date(rep.created_at).toLocaleDateString()}</span>
                           </div>
                         </div>
                       </div>
                     </div>
                   ))
                 )}
               </div>
             </div>
             
             <div className="mt-4 p-3.5 bg-cegid-blue-pale rounded-xl border border-cegid-blue-light">
               <p className="text-[11px] text-text-secondary leading-relaxed font-medium">
                 Summaries provide concise bullet points based on the current context. Reports generate comprehensive, structured documents combining information across multiple sources.
               </p>
             </div>
          </div>
          
          {/* Content Area */}
          <div className="flex-1 overflow-y-auto p-8 bg-white flex flex-col">
            {reportContent ? (
              <div className="max-w-3xl mx-auto w-full flex-1 flex flex-col">
                <div className="flex items-center justify-between pb-4 mb-6 border-b border-surface-border">
                  <div>
                    <h3 className="text-lg font-bold text-text-primary font-display">
                      {activeReport ? activeReport.title : `${reportType === "summary" ? "Summary" : "Full Report"} Workspace`}
                    </h3>
                    <p className="text-xs text-text-muted mt-1 font-medium">
                      Generated via {reportType} engine
                    </p>
                  </div>
                  {(activeReport || reportContent) && (
                    <button
                      onClick={async () => {
                        if (!activeReport) {
                          toast.error("Please select a saved report from history to download PDF");
                          return;
                        }
                        try {
                          await downloadAuthenticatedPdf(
                            `/reports/${encodeURIComponent(activeReport.id)}/pdf`,
                            `${activeReport.title.replace(/\s+/g, "_")}.pdf`
                          );
                        } catch { toast.error("PDF download failed"); }
                      }}
                      className={`flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold transition-all ${
                        activeReport 
                          ? "bg-cegid-blue text-white hover:bg-cegid-blue-dark shadow-sm" 
                          : "bg-surface-muted text-text-muted cursor-not-allowed"
                      }`}
                    >
                      <Download size={13} /> Download PDF
                    </button>
                  )}
                </div>
                <div className="prose prose-sm md:prose-base answer-content flex-grow">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>{reportContent}</ReactMarkdown>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center h-full text-text-muted">
                <FileBarChart size={48} className="mb-4 opacity-20" />
                <p className="text-sm font-semibold">No report generated yet.</p>
                <p className="text-xs mt-1">Select an option from the sidebar or select a past report from history to begin.</p>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
