"use client";
import Link from "next/link";
import { Activity, BarChart3, Database, ExternalLink, LineChart } from "lucide-react";
import { MONITORING_URLS, mlflowExperimentUrl } from "@/lib/monitoring";

const EXTERNAL_LINKS = [
  { label: "Grafana", href: MONITORING_URLS.grafana, icon: BarChart3 },
  { label: "Prometheus", href: MONITORING_URLS.prometheus, icon: LineChart },
  {
    label: "MLflow",
    href: mlflowExperimentUrl(process.env.NEXT_PUBLIC_MLFLOW_EXPERIMENT_ID ?? "2"),
    icon: Activity,
  },
] as const;

interface MonitoringLinksProps {
  compact?: boolean;
}

export function MonitoringLinks({ compact = false }: MonitoringLinksProps) {
  return (
    <footer className="border-t border-surface-border bg-white px-4 sm:px-6 py-2.5 flex-shrink-0">
      <div className={`flex ${compact ? "flex-wrap items-center gap-x-4 gap-y-1" : "flex-col sm:flex-row sm:items-center sm:justify-between gap-2"}`}>
        <p className="text-[10px] uppercase tracking-wider text-text-muted font-medium">
          Infrastructure monitoring
        </p>
        <div className="flex flex-wrap items-center gap-3 text-xs">
          {EXTERNAL_LINKS.map(({ label, href, icon: Icon }) => (
            <a
              key={label}
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-text-muted hover:text-cegid-blue transition-colors"
            >
              <Icon size={12} />
              {label}
              <ExternalLink size={10} className="opacity-60" />
            </a>
          ))}
          <Link
            href="/monitoring"
            className="inline-flex items-center gap-1 text-text-muted hover:text-cegid-blue transition-colors"
          >
            <Database size={12} />
            Redis logs
          </Link>
        </div>
      </div>
    </footer>
  );
}
