"use client";
import { Fragment } from "react";
import { useStore } from "@/lib/store";
import { AuthModal } from "./AuthModal";

/**
 * Shows the login modal until someone is signed in. Keyed by user, so component
 * state (selected message, suggestions, reports…) never survives a user change.
 */
export function RequireAuth({ children }: { children: React.ReactNode }) {
  const userId = useStore((s) => s.user?.id);
  if (!userId) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-surface-muted animate-fade-in">
        <AuthModal open={true} onClose={() => {}} preventClose={true} />
      </div>
    );
  }
  return <Fragment key={userId}>{children}</Fragment>;
}
