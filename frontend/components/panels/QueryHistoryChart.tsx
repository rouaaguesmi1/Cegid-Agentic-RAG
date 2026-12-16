"use client";
import React from "react";
import { useTranslation } from "@/lib/i18n";
import { isNumber } from "@/lib/format";

interface QueryHistoryChartProps {
  history: any[];
}

export function QueryHistoryChart({ history }: QueryHistoryChartProps) {
  const { t } = useTranslation();
  if (!history || history.length === 0) {
    return (
      <div className="flex items-center justify-center h-48 bg-slate-50 border border-dashed border-surface-border rounded-xl text-xs text-text-muted">
        No recent query history data available to graph.
      </div>
    );
  }

  // Reverse history so it reads chronologically from left to right
  const data = [...history].reverse();
  const limit = data.length;

  // Chart bounds & padding
  const width = 600;
  const height = 180;
  const paddingLeft = 45;
  const paddingRight = 45;
  const paddingTop = 20;
  const paddingBottom = 30;

  const chartWidth = width - paddingLeft - paddingRight;
  const chartHeight = height - paddingTop - paddingBottom;

  // Compute boundaries for Y-axis 1: Latency (ms)
  const latencies = data.map((d) => d.total_latency_ms || 0);
  const maxLatency = Math.max(...latencies, 500); // minimum scale limit
  const minLatency = 0;

  // Compute boundaries for Y-axis 2: Grounding (0 to 1)
  const maxGrounding = 1.0;
  const minGrounding = 0.0;

  // Helper to map coordinate values to SVG coordinates
  const getX = (index: number) => {
    if (limit <= 1) return paddingLeft + chartWidth / 2;
    return paddingLeft + (index / (limit - 1)) * chartWidth;
  };

  const getLatencyY = (latency: number) => {
    return (
      paddingTop +
      chartHeight -
      ((latency - minLatency) / (maxLatency - minLatency)) * chartHeight
    );
  };

  const getGroundingY = (grounding: number) => {
    return (
      paddingTop +
      chartHeight -
      ((grounding - minGrounding) / (maxGrounding - minGrounding)) * chartHeight
    );
  };

  // Generate SVG paths for Latency (Line + Area)
  const latencyPoints = data.map((d, i) => ({
    x: getX(i),
    y: getLatencyY(d.total_latency_ms || 0),
  }));

  const latencyLinePath =
    latencyPoints.length > 0
      ? `M ${latencyPoints[0].x} ${latencyPoints[0].y} ` +
        latencyPoints.slice(1).map((p) => `L ${p.x} ${p.y}`).join(" ")
      : "";

  const latencyAreaPath =
    latencyPoints.length > 0
      ? `${latencyLinePath} L ${latencyPoints[latencyPoints.length - 1].x} ${
          paddingTop + chartHeight
        } L ${latencyPoints[0].x} ${paddingTop + chartHeight} Z`
      : "";

  // Generate SVG paths for Grounding Score (Line)
  // Queries without a grounding value are skipped, not drawn at a made-up height.
  const groundingPoints = data.map((d, i) =>
    isNumber(d.grounding) ? { x: getX(i), y: getGroundingY(d.grounding) } : null
  );
  const groundingLinePath = groundingPoints
    .map((p, i) => (p ? `${i > 0 && groundingPoints[i - 1] ? "L" : "M"} ${p.x} ${p.y}` : ""))
    .join(" ")
    .trim();

  return (
    <div className="w-full">
      <div className="flex items-center justify-between mb-4">
        <div className="flex gap-4 text-xs font-semibold">
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-blue-500 block border border-blue-600"></span>
            <span className="text-text-secondary">Latency (ms)</span>
          </div>
          <div className="flex items-center gap-1.5">
            <span className="w-3 h-3 rounded-full bg-teal-500 block border border-teal-600"></span>
            <span className="text-text-secondary" title={t("groundingHint")}>{t("grounding")}</span>
          </div>
        </div>
        <span className="text-[10px] text-text-muted">
          Showing last {limit} executions
        </span>
      </div>

      <div className="relative overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="w-full h-auto min-w-[500px]"
        >
          {/* Grid lines */}
          {[0, 0.25, 0.5, 0.75, 1].map((ratio) => {
            const y = paddingTop + ratio * chartHeight;
            return (
              <line
                key={ratio}
                x1={paddingLeft}
                y1={y}
                x2={width - paddingRight}
                y2={y}
                stroke="#e2e8f0"
                strokeWidth="1"
                strokeDasharray="4 4"
              />
            );
          })}

          {/* Left Y Axis (Latency in ms) */}
          <text
            x={paddingLeft - 8}
            y={paddingTop + 4}
            textAnchor="end"
            className="text-[9px] fill-text-muted font-mono"
          >
            {Math.round(maxLatency)}
          </text>
          <text
            x={paddingLeft - 8}
            y={paddingTop + chartHeight / 2 + 4}
            textAnchor="end"
            className="text-[9px] fill-text-muted font-mono"
          >
            {Math.round((maxLatency + minLatency) / 2)}
          </text>
          <text
            x={paddingLeft - 8}
            y={paddingTop + chartHeight + 4}
            textAnchor="end"
            className="text-[9px] fill-text-muted font-mono"
          >
            0
          </text>

          {/* Right Y Axis (Grounding Quality) */}
          <text
            x={width - paddingRight + 8}
            y={paddingTop + 4}
            textAnchor="start"
            className="text-[9px] fill-text-muted font-mono"
          >
            1.0
          </text>
          <text
            x={width - paddingRight + 8}
            y={paddingTop + chartHeight / 2 + 4}
            textAnchor="start"
            className="text-[9px] fill-text-muted font-mono"
          >
            0.5
          </text>
          <text
            x={width - paddingRight + 8}
            y={paddingTop + chartHeight + 4}
            textAnchor="start"
            className="text-[9px] fill-text-muted font-mono"
          >
            0.0
          </text>

          {/* Latency Fill Area */}
          {latencyAreaPath && (
            <path
              d={latencyAreaPath}
              fill="url(#latencyGrad)"
              opacity="0.1"
            />
          )}

          {/* Latency Line */}
          {latencyLinePath && (
            <path
              d={latencyLinePath}
              fill="none"
              stroke="#3b82f6"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          )}

          {/* Grounding Line */}
          {groundingLinePath && (
            <path
              d={groundingLinePath}
              fill="none"
              stroke="#14b8a6"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeDasharray="1 0"
            />
          )}

          {/* Data Points Tooltips / Circles */}
          {data.map((d, i) => {
            const lp = latencyPoints[i];
            const gp = groundingPoints[i];
            return (
              <g key={i} className="group/dot cursor-pointer">
                {/* Latency Circle */}
                <circle
                  cx={lp.x}
                  cy={lp.y}
                  r="4"
                  fill="#ffffff"
                  stroke="#3b82f6"
                  strokeWidth="2"
                  className="transition-transform group-hover/dot:scale-150"
                />
                {/* Grounding Circle */}
                {gp && <circle
                  cx={gp.x}
                  cy={gp.y}
                  r="4"
                  fill="#ffffff"
                  stroke="#14b8a6"
                  strokeWidth="2"
                  className="transition-transform group-hover/dot:scale-150"
                />}
                
                {/* X Axis label (e.g. Query slice or index) */}
                <text
                  x={lp.x}
                  y={paddingTop + chartHeight + 15}
                  textAnchor="middle"
                  className="text-[8px] fill-text-muted font-mono"
                >
                  Q{data.length - i}
                </text>
              </g>
            );
          })}

          {/* Gradients */}
          <defs>
            <linearGradient id="latencyGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#3b82f6" />
              <stop offset="100%" stopColor="#3b82f6" stopOpacity="0" />
            </linearGradient>
          </defs>
        </svg>
      </div>
    </div>
  );
}
