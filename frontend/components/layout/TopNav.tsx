"use client";
import { useState } from "react";
import { HelpCircle, Globe, Settings, LogIn, LogOut, User, FolderOpen } from "lucide-react";
import { useStore, type Language } from "@/lib/store";
import clsx from "clsx";

interface TopNavProps {
  onSettingsOpen: () => void;
  onHelpOpen: () => void;
  onAuthOpen: () => void;
  onProfileOpen: () => void;
  onDocsOpen: () => void;
}

export function TopNav({ onSettingsOpen, onHelpOpen, onAuthOpen, onProfileOpen, onDocsOpen }: TopNavProps) {
  const { language, setLanguage, user, logout } = useStore();
  const [userDropOpen, setUserDropOpen] = useState(false);

  const initials = user ? (user.display_name || user.username).split(" ").map(w => w[0]).join("").toUpperCase().slice(0, 2) : "?";

  return (
    <header className="h-12 bg-white border-b border-surface-border flex items-center justify-between px-4 flex-shrink-0 z-10">
      {/* Left: Logo */}
      <div className="flex items-center gap-3">
        <CegidLogo />
        <span className="text-sm font-semibold text-text-primary font-display">AI Assistant</span>
        <span className="text-[10px] font-medium bg-cegid-blue-pale text-cegid-blue px-1.5 py-0.5 rounded-full">Beta</span>
      </div>

      {/* Right: actions */}
      <div className="flex items-center gap-1">
        <button onClick={onDocsOpen} className="p-2 rounded-lg hover:bg-surface-muted text-text-muted hover:text-cegid-blue transition-colors flex items-center gap-1 text-xs">
          <FolderOpen size={15} />
          <span className="hidden sm:inline">Files</span>
        </button>

        <button onClick={onHelpOpen} className="p-2 rounded-lg hover:bg-surface-muted text-text-muted hover:text-cegid-blue transition-colors flex items-center gap-1 text-xs">
          <HelpCircle size={15} />
          <span className="hidden sm:inline">Help</span>
        </button>

        {/* Language toggle */}
        <button onClick={() => setLanguage(language === "en" ? "fr" : "en")}
          className="p-2 rounded-lg hover:bg-surface-muted text-text-muted hover:text-cegid-blue transition-colors flex items-center gap-1 text-xs font-medium">
          <Globe size={15} />
          <span className="uppercase">{language}</span>
        </button>

        {/* Settings */}
        <button onClick={onSettingsOpen} className="p-2 rounded-lg hover:bg-surface-muted text-text-muted hover:text-cegid-blue transition-colors">
          <Settings size={15} />
        </button>

        {/* User avatar / login */}
        {user ? (
          <div className="relative">
            <button onClick={() => setUserDropOpen(!userDropOpen)}
              className="w-8 h-8 rounded-full bg-cegid-blue flex items-center justify-center text-white text-xs font-bold ml-1 cursor-pointer hover:bg-cegid-blue-dark transition-colors">
              {initials}
            </button>
            {userDropOpen && (
              <div className="absolute top-full right-0 mt-1 w-[200px] bg-white rounded-xl shadow-float border border-surface-border z-50 animate-fade-in">
                <div className="p-2 border-b border-surface-border">
                  <p className="text-xs font-semibold text-text-primary px-2">{user.display_name}</p>
                  <p className="text-[10px] text-text-muted px-2">@{user.username}</p>
                </div>
                <div className="p-1">
                  <button onClick={() => { setUserDropOpen(false); window.location.href = '/profile'; }}
                    className="w-full text-left px-3 py-2 rounded-lg text-sm text-text-secondary hover:bg-surface-muted flex items-center gap-2">
                    <User size={14} /> Profile Monitoring
                  </button>
                  <button onClick={() => { setUserDropOpen(false); logout(); }}
                    className="w-full text-left px-3 py-2 rounded-lg text-sm text-red-500 hover:bg-red-50 flex items-center gap-2">
                    <LogOut size={14} /> Log Out
                  </button>
                </div>
              </div>
            )}
          </div>
        ) : (
          <button onClick={onAuthOpen}
            className="ml-1 px-3 py-1.5 rounded-lg bg-cegid-blue text-white text-xs font-medium hover:bg-cegid-blue-dark transition-colors flex items-center gap-1.5">
            <LogIn size={13} /> Log In
          </button>
        )}
      </div>

      {/* Close dropdowns on outside click */}
      {userDropOpen && (
        <div className="fixed inset-0 z-40" onClick={() => { setUserDropOpen(false); }} />
      )}
    </header>
  );
}

function CegidLogo() {
  return (
    <svg width="48" height="20" viewBox="0 0 48 20" fill="none" xmlns="http://www.w3.org/2000/svg">
      <text x="0" y="16" fontFamily="'Space Grotesk', sans-serif" fontSize="18" fontWeight="700" fill="#1515E0">cegid</text>
    </svg>
  );
}
