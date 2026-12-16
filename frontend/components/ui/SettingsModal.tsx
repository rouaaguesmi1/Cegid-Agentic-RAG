"use client";
import { useEffect, useState } from "react";
import { useDialog } from "@/lib/useDialog";
import { X, Check } from "lucide-react";
import { useStore, type Mode, type Language } from "@/lib/store";
import { getSystemHealth, type SystemHealth } from "@/lib/api";
import { useTranslation } from "@/lib/i18n";
import clsx from "clsx";

interface SettingsModalProps { open: boolean; onClose: () => void; }

export function SettingsModal({ open, onClose }: SettingsModalProps) {
  const { mode, setMode, autoMode, setAutoMode, language, setLanguage, user, setUser } = useStore();
  const { t } = useTranslation();
  const [health, setHealth] = useState<SystemHealth | null | "error">(null);

  useEffect(() => {
    if (!open) return;
    setHealth(null);
    getSystemHealth().then(setHealth).catch(() => setHealth("error"));
  }, [open]);

  const dialogRef = useDialog(open, onClose);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      <div aria-hidden="true" className="absolute inset-0 bg-black/40 backdrop-blur-sm" onClick={onClose} />
      <div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="settingsmodal-title" className="relative bg-white rounded-2xl shadow-float w-[480px] max-h-[80vh] overflow-y-auto animate-slide-up">
        <div className="flex items-center justify-between p-5 border-b border-surface-border">
          <h2 id="settingsmodal-title" className="text-base font-bold text-text-primary font-display">Settings</h2>
          <button type="button" aria-label="Close" onClick={onClose} className="p-1.5 rounded-lg hover:bg-surface-muted text-text-muted transition-colors"><X aria-hidden="true" size={16} /></button>
        </div>
        <div className="p-5 space-y-6">
          <SettingSection title="Interface Language">
            <div className="flex gap-2">
              {(["en", "fr"] as Language[]).map((l) => (
                <button key={l} onClick={() => setLanguage(l)}
                  className={clsx("flex-1 py-2 rounded-lg border text-sm font-medium transition-all",
                    language === l ? "border-cegid-blue bg-cegid-blue text-white" : "border-surface-border hover:border-cegid-blue-light text-text-secondary")}>
                  {l === "en" ? "🇬🇧 English" : "🇫🇷 Français"}
                </button>
              ))}
            </div>
          </SettingSection>
          <SettingSection title="Default Query Mode">
            <div className="space-y-2">
              {([
                ["auto", "Auto", "Automatically picks the best mode"],
                ["classic", "Accurate", "Balanced speed and accuracy"],
                ["fast", "Fast", "Quick answers, minimal reasoning"],
                ["agentic", "Deep Think", "Multi-step reasoning, highest accuracy"],
                ["cegid", "Cegid Expert", "Dedicated fine-tuned assistant"],
              ] as [Mode | "auto", string, string][]).map(([k, label, desc]) => (
                <button key={k} onClick={() => {
                  if (k === "auto") setAutoMode(true);
                  else { setMode(k as Mode); setAutoMode(false); }
                  if (user) {
                    import("@/lib/api").then(({ updateProfile }) =>
                      updateProfile(user.username, undefined, undefined, {
                        ...user.preferences,
                        mode: k,
                      }).then(setUser).catch(() => {})
                    );
                  }
                }}
                  className={clsx("w-full text-left flex items-center gap-3 px-3 py-2.5 rounded-xl border transition-all",
                    (k === "auto" ? autoMode : mode === k && !autoMode) ? "border-cegid-blue bg-cegid-blue-bg" : "border-surface-border hover:border-cegid-blue-light")}>
                  <div className={clsx("w-4 h-4 rounded-full border-2 flex items-center justify-center flex-shrink-0",
                    (k === "auto" ? autoMode : mode === k && !autoMode) ? "border-cegid-blue bg-cegid-blue" : "border-surface-border")}>
                    {(k === "auto" ? autoMode : mode === k && !autoMode) && <Check size={9} className="text-white" />}
                  </div>
                  <div>
                    <p className="text-sm font-medium text-text-primary">{label}</p>
                    <p className="text-xs text-text-muted">{desc}</p>
                  </div>
                </button>
              ))}
            </div>
          </SettingSection>
          <SettingSection title={t("modelProvider")}>
            <div className="px-3 py-2.5 rounded-xl border border-surface-border bg-surface-muted">
              <p className="text-sm font-medium text-text-primary">
                {health === null ? t("loading") : health === "error" ? t("providerUnavailable") : (
                  <><span className="capitalize">{health.provider}</span> · <span className="font-mono text-xs">{health.active_model}</span></>
                )}
              </p>
              <p className="text-xs text-text-muted mt-0.5">{t("providerReadOnly")}</p>
            </div>
          </SettingSection>
          <SettingSection title="Voice & Accessibility">
            <label className="flex items-center justify-between cursor-pointer">
              <div>
                <p className="text-sm font-medium text-text-primary">Voice Input</p>
                <p className="text-xs text-text-muted">Use microphone to ask questions</p>
              </div>
              <ToggleSwitch defaultChecked={true} />
            </label>
          </SettingSection>
        </div>
        <div className="p-4 border-t border-surface-border flex justify-end">
          <button onClick={onClose} className="px-5 py-2 rounded-xl bg-cegid-blue text-white text-sm font-medium hover:bg-cegid-blue-dark transition-colors">Save & Close</button>
        </div>
      </div>
    </div>
  );
}

function SettingSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (<div><h3 className="text-xs font-semibold uppercase tracking-wider text-text-muted mb-3">{title}</h3>{children}</div>);
}

function ToggleSwitch({ defaultChecked }: { defaultChecked: boolean }) {
  const [on, setOn] = useState(defaultChecked);
  return (
    <button onClick={() => setOn(!on)} className={clsx("relative w-10 h-5 rounded-full transition-colors flex-shrink-0", on ? "bg-cegid-blue" : "bg-surface-border")}>
      <span className={clsx("absolute top-0.5 w-4 h-4 bg-white rounded-full shadow transition-transform", on ? "translate-x-5" : "translate-x-0.5")} />
    </button>
  );
}
