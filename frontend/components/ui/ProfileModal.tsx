"use client";
import { useState } from "react";
import { useDialog } from "@/lib/useDialog";
import { X, User, Lock, Camera, Save } from "lucide-react";
import { useStore } from "@/lib/store";
import { apiErrorMessage, updateProfile, changePassword } from "@/lib/api";
import { setToken } from "@/lib/session";
import { useTranslation } from "@/lib/i18n";
import toast from "react-hot-toast";
import clsx from "clsx";

interface ProfileModalProps { open: boolean; onClose: () => void; }

export function ProfileModal({ open, onClose }: ProfileModalProps) {
  const { user, setUser, chats, notes, files } = useStore();
  const { t: tr } = useTranslation();
  const [tab, setTab] = useState<"profile"|"security"|"activity">("profile");
  const [displayName, setDisplayName] = useState(user?.display_name ?? "");
  const [avatarUrl, setAvatarUrl] = useState(user?.avatar ?? "");
  const [oldPw, setOldPw] = useState(""); const [newPw, setNewPw] = useState("");
  const [saving, setSaving] = useState(false);

  const dialogRef = useDialog(open && Boolean(user), onClose);

  if (!open || !user) return null;

  const initials = (user.display_name || user.username).split(" ").map(w=>w[0]).join("").toUpperCase().slice(0,2);

  const handleSaveProfile = async () => {
    setSaving(true);
    try {
      const u = await updateProfile(user.username, displayName||undefined, avatarUrl||undefined);
      setUser(u); toast.success("Profile updated!");
    } catch { toast.error("Update failed"); } finally { setSaving(false); }
  };

  const handleChangePw = async () => {
    if (!oldPw||!newPw) { toast.error("Both fields required"); return; }
    if (newPw.length<8) { toast.error(tr("passwordTooShort")); return; }
    try {
      const res = await changePassword(user.username, oldPw, newPw);
      if (res.token) setToken(res.token); // the server may replace the session
      toast.success("Password changed!"); setOldPw(""); setNewPw("");
    } catch (err) { toast.error(apiErrorMessage(err, "Password change failed")); }
  };

  const tabs = [
    { key: "profile" as const, label: "Profile" },
    { key: "security" as const, label: "Security" },
    { key: "activity" as const, label: "Activity" },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose}/>
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="profilemodal-title" className="relative bg-white rounded-2xl shadow-float w-[480px] max-h-[80vh] overflow-hidden animate-slide-up flex flex-col">
        <div className="flex items-center justify-between p-5 border-b border-surface-border">
          <h2 id="profilemodal-title" className="text-base font-bold text-text-primary font-display flex items-center gap-2"><User size={18} className="text-cegid-blue"/> My Profile</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted"><X aria-hidden="true" size={16}/></button>
        </div>
        <div className="flex border-b border-surface-border px-4">
          {tabs.map(t=>(
            <button key={t.key} onClick={()=>setTab(t.key)} className={clsx("px-4 py-2.5 text-xs font-medium border-b-2 transition-colors",tab===t.key?"text-cegid-blue border-cegid-blue":"text-text-muted border-transparent hover:text-text-primary")}>{t.label}</button>
          ))}
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          {tab==="profile" && (
            <div className="space-y-5 animate-fade-in">
              <div className="flex items-center gap-4">
                <div className="w-16 h-16 rounded-full bg-cegid-blue flex items-center justify-center text-white text-lg font-bold">{initials}</div>
                <div><p className="text-sm font-bold text-text-primary">{user.display_name||user.username}</p><p className="text-xs text-text-muted">@{user.username}</p>
                  <p className="text-[10px] text-text-muted mt-1">Joined {new Date(user.created_at).toLocaleDateString()}</p></div>
              </div>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Display Name</label>
                <input value={displayName} onChange={e=>setDisplayName(e.target.value)} className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue"/></div>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Avatar URL</label>
                <input value={avatarUrl} onChange={e=>setAvatarUrl(e.target.value)} placeholder="https://..." className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue"/></div>
              <button onClick={handleSaveProfile} disabled={saving} className="w-full py-2.5 rounded-xl bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors disabled:opacity-60 flex items-center justify-center gap-2">
                <Save size={14}/> {saving?"Saving…":"Save Changes"}</button>
            </div>
          )}
          {tab==="security" && (
            <div className="space-y-4 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary flex items-center gap-2"><Lock size={14}/> Change Password</h3>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">Current Password</label>
                <input type="password" value={oldPw} onChange={e=>setOldPw(e.target.value)} className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue"/></div>
              <div><label className="text-xs font-medium text-text-secondary block mb-1">New Password</label>
                <input type="password" placeholder={tr("passwordHint")} value={newPw} onChange={e=>setNewPw(e.target.value)} className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue"/></div>
              <button onClick={handleChangePw} className="w-full py-2.5 rounded-xl bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors">Change Password</button>
            </div>
          )}
          {tab==="activity" && (
            <div className="space-y-4 animate-fade-in">
              <h3 className="text-sm font-bold text-text-primary">Your Activity</h3>
              <div className="grid grid-cols-3 gap-3">
                <div className="bg-cegid-blue-bg rounded-xl p-3 text-center"><p className="text-lg font-bold text-cegid-blue">{chats.length}</p><p className="text-[10px] text-text-muted">Chats</p></div>
                <div className="bg-cegid-blue-bg rounded-xl p-3 text-center"><p className="text-lg font-bold text-cegid-blue">{notes.length}</p><p className="text-[10px] text-text-muted">Notes</p></div>
                <div className="bg-cegid-blue-bg rounded-xl p-3 text-center"><p className="text-lg font-bold text-cegid-blue">{files.length}</p><p className="text-[10px] text-text-muted">Files</p></div>
              </div>
              <div><h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">Recent Chats</h4>
                {chats.slice(0,5).map(c=>(
                  <div key={c.id} className="px-3 py-2 rounded-lg bg-surface-muted text-xs mb-1">
                    <span className="font-medium text-text-primary">{c.title}</span>
                    <span className="float-right text-text-muted">{c.messages.length} msgs</span>
                  </div>
                ))}
                {chats.length===0&&<p className="text-xs text-text-muted text-center py-2">No chats yet</p>}
              </div>
              <div><h4 className="text-xs font-semibold text-text-muted uppercase tracking-wider mb-2">Uploaded Files</h4>
                {files.slice(0,5).map(f=>(
                  <div key={f.filename} className="px-3 py-2 rounded-lg bg-surface-muted text-xs mb-1">
                    <span className="font-medium text-text-primary">{f.filename}</span>
                    <span className="float-right text-text-muted">{f.chunks} chunks</span>
                  </div>
                ))}
                {files.length===0&&<p className="text-xs text-text-muted text-center py-2">No files uploaded</p>}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
