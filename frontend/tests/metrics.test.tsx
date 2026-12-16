import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MetricsCards } from "@/components/panels/MetricsCards";
import { num, pct, secs } from "@/lib/format";
import type { MetricsAggregate, SystemHealth } from "@/lib/api";

describe("missing measurements", () => {
  it("format as n/a, never as a fake zero", () => {
    for (const v of [null, undefined, NaN]) {
      expect(pct(v as number | null)).toBe("n/a");
      expect(secs(v as number | null)).toBe("n/a");
      expect(num(v as number | null)).toBe("n/a");
    }
    expect(pct(0)).toBe("0%");
    expect(secs(1500)).toBe("1.50s");
  });

  it("render as n/a in the metrics cards", () => {
    const health = { status: "ok", uptime_seconds: 5, memory_usage_mb: null, cpu_percent: null, total_chunks: 3,
      total_sessions: 1, total_messages: 2, total_feedback: 0, cache_size: 0 } as unknown as SystemHealth;
    const metrics = { total_queries: 2, avg_similarity: null, avg_top_similarity: null, avg_grounding: null,
      not_found_rate: null, avg_retrieval_ms: null, avg_generation_ms: null, avg_total_ms: null,
      avg_tokens_total: null, feedback: { up: 0, down: 0, none: 2 }, feedback_ratio: null,
      evaluation: null } as unknown as MetricsAggregate;
    render(<MetricsCards systemHealth={health} metrics={metrics} />);

    expect(screen.getAllByText("n/a").length).toBeGreaterThanOrEqual(3);   // CPU, latency, grounding, feedback
    expect(screen.getByText("RAM: n/a")).toBeInTheDocument();
    expect(screen.getByText("Not evaluated yet")).toBeInTheDocument();
    expect(screen.queryByText("NaN%")).not.toBeInTheDocument();
    expect(screen.queryByText("0%")).not.toBeInTheDocument();
  });
});
