"use client";
import { useState, useEffect } from "react";
import { useDialog } from "@/lib/useDialog";
import { X, HelpCircle, MessageSquare, Send, Ticket, Info, Lightbulb, BookOpen } from "lucide-react";
import { getHelpOverview, submitTicket, getTickets } from "@/lib/api";
import { useStore } from "@/lib/store";
import toast from "react-hot-toast";
import clsx from "clsx";

interface HelpModalProps { open: boolean; onClose: () => void; }

export function HelpModal({ open, onClose }: HelpModalProps) {
  const { user } = useStore();
  const [tab, setTab] = useState<"overview"|"how"|"contact"|"tickets">("overview");
  const [overview, setOverview] = useState<any>(null);
  const [subject, setSubject] = useState("");
  const [message, setMessage] = useState("");
  const [category, setCategory] = useState("general");
  const [tickets, setTickets] = useState<any[]>([]);
  const [sending, setSending] = useState(false);

  useEffect(() => {
    if (!open) return;
    getHelpOverview().then(setOverview).catch(() => {});
    getTickets(user?.username ?? "anonymous").then(setTickets).catch(() => {});
  }, [open, user]);

  const dialogRef = useDialog(open, onClose);

  if (!open) return null;

  const handleSubmit = async () => {
    if (!subject.trim() || !message.trim()) { toast.error("Subject and message required"); return; }
    setSending(true);
    try {
      await submitTicket(user?.username ?? "anonymous", subject.trim(), message.trim(), category);
      toast.success("Ticket submitted!"); setSubject(""); setMessage("");
      setTickets(await getTickets(user?.username ?? "anonymous"));
      setTab("tickets");
    } catch { toast.error("Failed to submit"); } finally { setSending(false); }
  };

  const tabList = [
    { key: "overview" as const, label: "Overview", icon: <Info size={14}/> },
    { key: "how" as const, label: "How It Works", icon: <Lightbulb size={14}/> },
    { key: "contact" as const, label: "Contact", icon: <MessageSquare size={14}/> },
    { key: "tickets" as const, label: "My Tickets", icon: <Ticket size={14}/> },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose}/>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="helpmodal-title" className="relative bg-white rounded-2xl shadow-float w-[560px] max-h-[80vh] overflow-hidden animate-slide-up flex flex-col">
        <div className="flex items-center justify-between p-5 border-b border-surface-border">
          <h2 id="helpmodal-title" className="text-base font-bold text-text-primary font-display flex items-center gap-2">
            <HelpCircle size={18} className="text-cegid-blue"/> Help & Support
          </h2>
          <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted"><X aria-hidden="true" size={16}/></button>
        </div>
        <div className="flex border-b border-surface-border px-4">
          {tabList.map(t=>(
            <button key={t.key} onClick={()=>setTab(t.key)} className={clsx("flex items-center gap-1.5 px-3 py-2.5 text-xs font-medium border-b-2 transition-colors", tab===t.key?"text-cegid-blue border-cegid-blue":"text-text-muted border-transparent hover:text-text-primary")}>{t.icon} {t.label}</button>
          ))}
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          {tab==="overview" && (
            <div className="space-y-4 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary">What is this system?</h3>
              <p className="text-sm text-text-secondary leading-relaxed">{overview?.description ?? "AI-powered assistant that answers questions about your documents."}</p>
              <div className="grid grid-cols-2 gap-2 mt-3">
                {(overview?.features ?? ["PDF upload","Semantic search","Bilingual","Voice","Reports","Notes"]).map((f:string,i:number)=>(
                  <div key={i} className="flex items-center gap-2 px-3 py-2 rounded-lg bg-cegid-blue-bg text-xs text-cegid-blue font-medium"><BookOpen size={12}/>{f}</div>
                ))}
              </div>
              {overview?.modes && <div className="mt-4 space-y-2"><h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider">Modes</h4>
                {Object.entries(overview.modes).map(([k,v])=>(
                  <div key={k} className="px-3 py-2 rounded-lg bg-surface-muted text-xs"><span className="font-semibold text-text-primary capitalize">{k}:</span> <span className="text-text-secondary">{v as string}</span></div>
                ))}</div>}
            </div>
          )}
          {tab==="how" && (
            <div className="space-y-3 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary">How the System Works</h3>
              {[{s:"1",t:"Upload Documents",d:"Drag and drop PDFs. They are processed, chunked, and indexed automatically."},
                {s:"2",t:"Ask Questions",d:"Type or speak your question. Language is auto-detected (EN/FR)."},
                {s:"3",t:"Smart Retrieval",d:"Semantic + keyword search with RRF fusion and cross-encoder reranking."},
                {s:"4",t:"AI Generation",d:"Top chunks sent to AI model for a grounded, source-cited answer."},
                {s:"5",t:"Feedback Loop",d:"Rate answers with 👍/👎 to improve system quality over time."}
              ].map(item=>(
                <div key={item.s} className="flex gap-3 items-start">
                  <div className="w-7 h-7 rounded-full bg-cegid-blue text-white flex items-center justify-center text-xs font-bold flex-shrink-0">{item.s}</div>
                  <div><p className="text-sm font-semibold text-text-primary">{item.t}</p><p className="text-xs text-text-secondary mt-0.5">{item.d}</p></div>
                </div>
              ))}
            </div>
          )}
          {tab==="contact" && (
            <div className="space-y-4 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary">Submit a Ticket</h3>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Category</label>
                <select value={category} onChange={e=>setCategory(e.target.value)} className="w-full border border-surface-border rounded-xl px-3 py-2 text-sm focus:outline-none focus:border-cegid-blue">
                  <option value="general">General</option><option value="bug">Bug Report</option><option value="feature">Feature Request</option><option value="complaint">Complaint</option>
                </select></div>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Subject</label>
                <input value={subject} onChange={e=>setSubject(e.target.value)} placeholder="Brief description" className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue"/></div>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Message</label>
                <textarea value={message} onChange={e=>setMessage(e.target.value)} placeholder="Describe your issue..." rows={4} className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue resize-none"/></div>
              <button onClick={handleSubmit} disabled={sending} className="w-full py-2.5 rounded-xl bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors disabled:opacity-60 flex items-center justify-center gap-2">
                <Send size={14}/> {sending?"Sending…":"Submit Ticket"}</button>
            </div>
          )}
          {tab==="tickets" && (
            <div className="space-y-3 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary">My Tickets</h3>
              {tickets.length===0?<p className="text-sm text-text-muted py-4 text-center">No tickets yet.</p>:
              tickets.map((t:any)=>(
                <div key={t.id} className="p-3 rounded-xl border border-surface-border bg-surface-muted">
                  <div className="flex items-center justify-between mb-1">
                    <span className="text-xs font-semibold text-text-primary">{t.subject}</span>
                    <span className={clsx("text-[10px] px-2 py-0.5 rounded-full font-medium",t.status==="open"?"bg-yellow-100 text-yellow-700":"bg-green-100 text-green-700")}>{t.status}</span>
                  </div>
                  <p className="text-xs text-text-secondary">{t.message}</p>
                  <p className="text-[10px] text-text-muted mt-1">{new Date(t.created_at).toLocaleString()}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
