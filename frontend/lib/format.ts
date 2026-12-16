/** Formatters that show a missing measurement as "n/a" instead of a fake zero. */
type Num = number | null | undefined;

export const isNumber = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const pct = (v: Num) => (isNumber(v) ? `${(v * 100).toFixed(0)}%` : "n/a");
export const secs = (ms: Num, digits = 2) => (isNumber(ms) ? `${(ms / 1000).toFixed(digits)}s` : "n/a");
export const num = (v: Num, digits = 0) => (isNumber(v) ? v.toFixed(digits) : "n/a");
