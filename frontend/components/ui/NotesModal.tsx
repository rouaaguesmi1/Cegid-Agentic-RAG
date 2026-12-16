"use client";
import { useState, useEffect } from "react";
import { useDialog } from "@/lib/useDialog";
import { X, BookOpen, Plus, Pencil, Trash2, Check, Download } from "lucide-react";
import { useStore } from "@/lib/store";
import { getNotes, createNote, updateNote as updateNoteAPI, deleteNoteAPI, downloadAuthenticatedPdf } from "@/lib/api";
import toast from "react-hot-toast";
import clsx from "clsx";

interface NotesModalProps { open: boolean; onClose: () => void; }

export function NotesModal({ open, onClose }: NotesModalProps) {
  const { user, notes, setNotes, addNote, updateNote, deleteNote, activeChatId } = useStore();
  const [showForm, setShowForm] = useState(false);
  const [editId, setEditId] = useState<string|null>(null);
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!open || !user) return;
    setLoading(true);
    getNotes().then(backendNotes => {
      setNotes(backendNotes.map(n => ({
        id: n.id, title: n.title, content: n.content,
        userId: n.user_id, chatId: n.chat_id,
        createdAt: new Date(n.created_at).getTime(),
        updatedAt: new Date(n.updated_at).getTime(),
      })));
    }).catch(() => {}).finally(() => setLoading(false));
  }, [open, user]);

  const dialogRef = useDialog(open, onClose);

  if (!open) return null;

  const handleCreate = async () => {
    if (!title.trim()) { toast.error("Title required"); return; }
    try {
      const n = await createNote(title.trim(), content.trim(), activeChatId ?? undefined);
      addNote({ title: n.title, content: n.content, userId: n.user_id });
      setTitle(""); setContent(""); setShowForm(false);
      toast.success("Note created!");
      const fresh = await getNotes();
      setNotes(fresh.map(n => ({ id: n.id, title: n.title, content: n.content, userId: n.user_id, createdAt: new Date(n.created_at).getTime(), updatedAt: new Date(n.updated_at).getTime() })));
    } catch { toast.error("Failed to create note"); }
  };

  const handleUpdate = async (id: string) => {
    try {
      await updateNoteAPI(id, title||undefined, content||undefined);
      updateNote(id, { title, content });
      setEditId(null); setTitle(""); setContent("");
      toast.success("Note updated!");
    } catch { toast.error("Failed to update"); }
  };

  const handleDelete = async (id: string) => {
    try {
      await deleteNoteAPI(id);
      deleteNote(id);
      toast.success("Note deleted");
    } catch { toast.error("Failed to delete"); }
  };

  const handleDownloadPdf = async (noteId: string, noteTitle: string) => {
    try {
      await downloadAuthenticatedPdf(`/notes/${encodeURIComponent(noteId)}/pdf`, `${noteTitle.replace(/\s+/g, "_")}.pdf`);
    } catch { toast.error("PDF download failed"); }
  };

  const startEdit = (n: any) => {
    setEditId(n.id); setTitle(n.title); setContent(n.content); setShowForm(false);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose}/>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="notesmodal-title" className="relative bg-white rounded-2xl shadow-float w-[520px] max-h-[80vh] overflow-hidden animate-slide-up flex flex-col">
        <div className="flex items-center justify-between p-5 border-b border-surface-border">
          <h2 id="notesmodal-title" className="text-base font-bold text-text-primary font-display flex items-center gap-2"><BookOpen size={18} className="text-cegid-blue"/> Notes</h2>
          <div className="flex items-center gap-2">
            <button onClick={()=>{setShowForm(!showForm);setEditId(null);setTitle("");setContent("");}} className="text-xs text-cegid-blue hover:underline flex items-center gap-1"><Plus size={12}/> New</button>
            <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted"><X aria-hidden="true" size={16}/></button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-5 space-y-3">
          {showForm && (
            <div className="p-4 rounded-xl border border-cegid-blue-pale bg-cegid-blue-bg space-y-2 animate-fade-in">
              <input value={title} onChange={e=>setTitle(e.target.value)} placeholder="Note title" className="w-full border border-surface-border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-cegid-blue bg-white"/>
              <textarea value={content} onChange={e=>setContent(e.target.value)} placeholder="Write your note..." rows={4} className="w-full border border-surface-border rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-cegid-blue resize-none bg-white"/>
              <button onClick={handleCreate} className="w-full py-2 rounded-lg bg-cegid-blue text-white text-xs font-medium hover:bg-cegid-blue-dark transition-colors">Save Note</button>
            </div>
          )}
          {loading && <p className="text-xs text-text-muted text-center py-4">Loading notes…</p>}
          {!loading && notes.length===0 && !showForm && <p className="text-sm text-text-muted text-center py-8">No notes yet. Create one!</p>}
          {notes.map(n => (
            <div key={n.id} className="p-3 rounded-xl border border-surface-border bg-white hover:shadow-card transition-shadow">
              {editId===n.id ? (
                <div className="space-y-2 animate-fade-in">
                  <input value={title} onChange={e=>setTitle(e.target.value)} className="w-full border border-surface-border rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-cegid-blue"/>
                  <textarea value={content} onChange={e=>setContent(e.target.value)} rows={3} className="w-full border border-surface-border rounded-lg px-3 py-1.5 text-sm focus:outline-none focus:border-cegid-blue resize-none"/>
                  <div className="flex gap-2">
                    <button onClick={()=>handleUpdate(n.id)} className="flex-1 py-1.5 rounded-lg bg-cegid-blue text-white text-xs font-medium hover:bg-cegid-blue-dark flex items-center justify-center gap-1"><Check size={12}/> Save</button>
                    <button onClick={()=>{setEditId(null);setTitle("");setContent("");}} className="px-3 py-1.5 rounded-lg border border-surface-border text-xs text-text-muted hover:bg-surface-muted">Cancel</button>
                  </div>
                </div>
              ) : (
                <>
                  <div className="flex items-start justify-between">
                    <div className="flex-1 min-w-0">
                      <p className="text-sm font-semibold text-text-primary">{n.title}</p>
                      <p className="text-xs text-text-secondary mt-1 line-clamp-3 whitespace-pre-wrap">{n.content}</p>
                    </div>
                    <div className="flex items-center gap-1 ml-2 flex-shrink-0">
                      <button onClick={() => handleDownloadPdf(n.id, n.title)} className="p-1 rounded text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg transition-colors" title="Download as PDF"><Download size={13}/></button>
                      <button onClick={()=>startEdit(n)} className="p-1 rounded text-text-muted hover:text-cegid-blue hover:bg-cegid-blue-bg transition-colors" title="Edit note"><Pencil size={13}/></button>
                      <button onClick={()=>handleDelete(n.id)} className="p-1 rounded text-text-muted hover:text-red-500 hover:bg-red-50 transition-colors" title="Delete note"><Trash2 size={13}/></button>
                    </div>
                  </div>
                  <p className="text-[10px] text-text-muted mt-2">{n.updatedAt ? new Date(n.updatedAt).toLocaleString() : new Date(n.createdAt).toLocaleString()}</p>
                </>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
