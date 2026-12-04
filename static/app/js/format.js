// Small formatting helpers shared by every view.

const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

/** Escape text before putting it into HTML. Everything from the logs goes through this. */
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ESC[c]);

/** Seconds → "m:ss" or "h:mm:ss". */
export function dur(seconds) {
  if (seconds == null || !isFinite(seconds)) return "—";
  let s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  s %= 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + ":" + String(s).padStart(2, "0");
}

/** Seconds → "h:mm" (split times, gaps). */
export function hm(seconds) {
  if (seconds == null || !isFinite(seconds)) return "—";
  const m = Math.floor(Math.max(0, seconds) / 60);
  return `${Math.floor(m / 60)}:${String(m % 60).padStart(2, "0")}`;
}

/** Hub-clock epoch seconds → local "HH:MM". */
export function clockTime(epoch, offset = 0) {
  const d = new Date((epoch - offset) * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

/** 1 → "1st", 2 → "2nd"… */
export function ordinal(n) {
  const v = n % 100;
  const suf = (v >= 11 && v <= 13) ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th");
  return `${n}${suf}`;
}
