"use client";
import { useEffect, useState } from "react";
import { useStore } from "@/lib/store";
import { MetricsDashboard } from "@/components/panels/MetricsDashboard";
import { MonitoringLinks } from "@/components/layout/MonitoringLinks";
import { RequireAuth } from "@/components/ui/RequireAuth";
import { ArrowLeft, User, Activity, Database } from "lucide-react";
import Link from "next/link";
import { getFiles, getSystemHealth } from "@/lib/api";

export default function ProfilePage() {
  return <RequireAuth><ProfileContent /></RequireAuth>;
}

function ProfileContent() {
  const { user } = useStore();
  const [fileCount, setFileCount] = useState(0);
  const [status, setStatus] = useState("…");

  useEffect(() => {
    if (!user) return;
    getFiles().then(files => setFileCount(files.length)).catch(() => {});
    getSystemHealth().then((h) => setStatus(h.status)).catch(() => setStatus("unreachable"));
  }, [user?.id]);

  const initials = user ? (user.display_name || user.username).split(" ").map(w => w[0]).join("").toUpperCase().slice(0, 2) : "?";

  return (
    <div className="min-h-screen bg-surface-muted flex flex-col">
      <header className="h-14 bg-white border-b border-surface-border flex items-center px-6 gap-4 shadow-sm flex-shrink-0">
        <Link href="/" className="p-2 -ml-2 rounded-lg hover:bg-surface-muted text-text-secondary transition-colors">
          <ArrowLeft size={18} />
        </Link>
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 rounded-full bg-cegid-blue flex items-center justify-center text-white text-xs font-bold">
            {initials}
          </div>
          <div>
            <h1 className="text-sm font-bold text-text-primary leading-tight">{user?.display_name || "Profile"}</h1>
            <p className="text-[10px] text-text-muted leading-tight">Profile & RAG metrics</p>
          </div>
        </div>
      </header>

      <main className="flex-1 overflow-y-auto p-6">
        <div className="max-w-6xl mx-auto space-y-6">
          
          {/* User Stats Overview */}
          <section className="bg-white rounded-2xl shadow-card border border-surface-border p-5">
            <h2 className="text-sm font-semibold text-text-primary flex items-center gap-2 mb-4">
              <User size={16} className="text-cegid-blue" /> Account Details
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div className="p-4 bg-surface-muted rounded-xl border border-surface-border flex items-center gap-3">
                <Database size={20} className="text-cegid-blue" />
                <div>
                  <p className="text-xs text-text-muted">Indexed Documents</p>
                  <p className="text-lg font-bold text-text-primary">{fileCount}</p>
                </div>
              </div>
              <div className="p-4 bg-surface-muted rounded-xl border border-surface-border flex items-center gap-3">
                <Activity size={20} className="text-green-500" />
                <div>
                  <p className="text-xs text-text-muted">System Status</p>
                  <p className={`text-lg font-bold capitalize ${status === "healthy" ? "text-green-600" : "text-text-primary"}`}>{status}</p>
                </div>
              </div>
              <div className="p-4 bg-surface-muted rounded-xl border border-surface-border flex items-center gap-3">
                <User size={20} className="text-purple-500" />
                <div>
                  <p className="text-xs text-text-muted">Username</p>
                  <p className="text-lg font-bold text-text-primary">{user?.username}</p>
                </div>
              </div>
            </div>
          </section>

          {/* MLOps & Explainability Dashboard */}
          <section className="bg-white rounded-2xl shadow-card border border-surface-border overflow-hidden">
            <div className="p-5 border-b border-surface-border bg-slate-50">
              <h2 className="text-sm font-semibold text-text-primary flex items-center gap-2">
                <Activity size={16} className="text-cegid-blue" /> 
                System Analytics & Explainability (LIME)
              </h2>
              <p className="text-xs text-text-muted mt-1">
                Monitor retrieval quality, latency, and word attributions. Open Grafana, Prometheus, MLflow, and Redis logs from the footer below.
              </p>
            </div>
            
            <div className="p-2">
              <MetricsDashboard />
            </div>
          </section>

        </div>
      </main>
      <MonitoringLinks />
    </div>
  );
}
