"use client";
import { useState } from "react";
import { X, LogIn, UserPlus, Eye, EyeOff } from "lucide-react";
import { apiErrorMessage, registerUser, loginUser } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import { useStore } from "@/lib/store";
import toast from "react-hot-toast";
import clsx from "clsx";
import { useDialog } from "@/lib/useDialog";

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  preventClose?: boolean;
}

export function AuthModal({ open, onClose, preventClose = false }: AuthModalProps) {
  const { login } = useStore();
  const { t } = useTranslation();
  const [tab, setTab] = useState<"login" | "signup">("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const dialogRef = useDialog(open, onClose, { preventClose });

  if (!open) return null;
  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (loading) return;
    if (tab === "login") handleLogin();
    else handleSignup();
  };

  const handleLogin = async () => {
    if (!username.trim() || !password.trim()) { setError("All fields required"); return; }
    setLoading(true); setError("");
    try {
      const user = await loginUser(username.trim(), password);
      login(user, user.token);
      toast.success(`Welcome back, ${user.display_name}!`);
      onClose();
    } catch (err: any) {
      setError(apiErrorMessage(err, "Login failed. Is the backend running?"));
    } finally { setLoading(false); }
  };

  const handleSignup = async () => {
    if (!username.trim() || !password.trim()) { setError("All fields required"); return; }
    if (password.length < 8) { setError(t("passwordTooShort")); return; }
    setLoading(true); setError("");
    try {
      const user = await registerUser(username.trim(), password, displayName.trim() || username.trim());
      login(user, user.token);
      toast.success(`Account created! Welcome, ${user.display_name}!`);
      onClose();
    } catch (err: any) {
      setError(apiErrorMessage(err, "Registration failed"));
    } finally { setLoading(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div className="absolute inset-0 bg-black/50 backdrop-blur-sm" aria-hidden="true" onClick={() => !preventClose && onClose()} />
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="auth-title"
        className="relative bg-white rounded-2xl shadow-float w-[420px] max-w-[calc(100vw-2rem)] animate-slide-up overflow-hidden">
        {/* Header */}
        <div className="bg-gradient-to-r from-cegid-blue to-cegid-blue-dark p-6 text-white text-center">
          <div className="w-12 h-12 rounded-2xl bg-white/20 flex items-center justify-center mx-auto mb-3" aria-hidden="true">
            {tab === "login" ? <LogIn size={22} /> : <UserPlus size={22} />}
          </div>
          <h2 id="auth-title" className="text-lg font-bold font-display">
            {tab === "login" ? "Welcome Back" : "Create Account"}
          </h2>
          <p className="text-sm text-blue-100 mt-1">
            {tab === "login" ? "Sign in to your account" : "Join the RAG Intelligence System"}
          </p>
        </div>

        {/* Tab toggle */}
        <div className="flex border-b border-surface-border" role="tablist">
          <button type="button" role="tab" aria-selected={tab === "login"}
            onClick={() => { setTab("login"); setError(""); }}
            className={clsx("flex-1 py-2.5 text-sm font-medium transition-colors",
              tab === "login" ? "text-cegid-blue border-b-2 border-cegid-blue" : "text-text-muted hover:text-text-primary")}
          >
            Log In
          </button>
          <button type="button" role="tab" aria-selected={tab === "signup"}
            onClick={() => { setTab("signup"); setError(""); }}
            className={clsx("flex-1 py-2.5 text-sm font-medium transition-colors",
              tab === "signup" ? "text-cegid-blue border-b-2 border-cegid-blue" : "text-text-muted hover:text-text-primary")}
          >
            Sign Up
          </button>
        </div>

        {/* Form */}
        <form className="p-5 space-y-4" onSubmit={submit} noValidate>
          {error && (
            <div id="auth-error" role="alert" className="px-3 py-2 bg-red-50 border border-red-200 rounded-lg text-xs text-red-700">{error}</div>
          )}

          <div>
            <label htmlFor="auth-username" className="text-xs font-medium text-text-secondary block mb-1.5">{t("username")}</label>
            <input id="auth-username" name="username" autoComplete="username" required
              aria-invalid={Boolean(error)} aria-describedby={error ? "auth-error" : undefined}
              value={username} onChange={(e) => setUsername(e.target.value)}
              placeholder="Enter username"
              className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue transition-colors"
            />
          </div>

          {tab === "signup" && (
            <div>
              <label htmlFor="auth-display-name" className="text-xs font-medium text-text-secondary block mb-1.5">{t("displayName")}</label>
              <input id="auth-display-name" name="display_name" autoComplete="nickname"
                value={displayName} onChange={(e) => setDisplayName(e.target.value)}
                placeholder="Your display name"
                className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue transition-colors"
              />
            </div>
          )}

          <div>
            <label htmlFor="auth-password" className="text-xs font-medium text-text-secondary block mb-1.5">{t("password")}</label>
            <div className="relative">
              <input id="auth-password" name="password" required
                autoComplete={tab === "login" ? "current-password" : "new-password"}
                aria-invalid={Boolean(error)} aria-describedby={error ? "auth-error" : undefined}
                type={showPw ? "text" : "password"}
                value={password} onChange={(e) => setPassword(e.target.value)}
                placeholder={tab === "signup" ? t("passwordHint") : "Enter password"}
                className="w-full border border-surface-border rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:border-cegid-blue transition-colors pr-10"
              />
              <button type="button" onClick={() => setShowPw(!showPw)}
                aria-label={showPw ? t("hidePassword") : t("showPassword")} aria-pressed={showPw}
                className="absolute right-3 top-1/2 -translate-y-1/2 text-text-muted hover:text-text-primary">
                {showPw ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <button type="submit" disabled={loading} aria-busy={loading}
            className="w-full py-2.5 rounded-xl bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors disabled:opacity-60"
          >
            {loading ? "Please wait…" : tab === "login" ? "Log In" : "Create Account"}
          </button>
        </form>

        {/* Close */}
        {!preventClose && (
          <button type="button" onClick={onClose} aria-label={t("close")} className="absolute top-3 right-3 p-1.5 rounded-lg text-white/70 hover:text-white hover:bg-white/20 transition-colors">
            <X size={16} />
          </button>
        )}
      </div>
    </div>
  );
}
