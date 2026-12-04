// Line icons (24×24, stroke = currentColor unless a colour is given). Decorative: the text
// next to them carries the meaning.

const P = {
  tv: '<rect x="3" y="4" width="18" height="12" rx="2"></rect><path d="M8 20h8M12 16v4"></path>',
  gear: '<circle cx="12" cy="12" r="3"></circle><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"></path>',
  chevron: '<path d="M6 9l6 6 6-6"></path>',
  "chevron-right": '<path d="M9 6l6 6-6 6"></path>',
  close: '<path d="M6 6l12 12M18 6L6 18"></path>',
  skull: '<path d="M12 3a7 7 0 0 0-7 7v3l2 2v4h10v-4l2-2v-3a7 7 0 0 0-7-7Z"></path><circle cx="9" cy="11" r="1.4"></circle><circle cx="15" cy="11" r="1.4"></circle><path d="M10.5 19v-2M13.5 19v-2"></path>',
  swords: '<path d="M14.5 17.5L3 6V3h3l11.5 11.5M13 19l6-6M16 16l4 4M19 21l2-2"></path><path d="M9.5 17.5L21 6V3h-3L6.5 14.5M11 19l-6-6M8 16l-4 4M5 21l-2-2"></path>',
  flag: '<path d="M5 21V4M5 4h12l-2.5 4L17 12H5"></path>',
  up: '<path d="M12 19V5M5 12l7-7 7 7"></path>',
  map: '<path d="M9 4L3 6v14l6-2 6 2 6-2V4l-6 2-6-2Z"></path><path d="M9 4v14M15 6v14"></path>',
  pin: '<path d="M12 21s-6-5.5-6-11a6 6 0 0 1 12 0c0 5.5-6 11-6 11Z"></path><circle cx="12" cy="10" r="2"></circle>',
  link: '<path d="M9 12h6M10 7H7a5 5 0 0 0 0 10h3M14 7h3a5 5 0 0 1 0 10h-3"></path>',
  user: '<circle cx="12" cy="8" r="4"></circle><path d="M4 21a8 8 0 0 1 16 0"></path>',
  warn: '<path d="M12 3L22 20H2Z"></path><path d="M12 10v4M12 17h.01"></path>',
  grip: '<circle cx="9" cy="6" r="1.6" fill="currentColor" stroke="none"></circle><circle cx="15" cy="6" r="1.6" fill="currentColor" stroke="none"></circle><circle cx="9" cy="12" r="1.6" fill="currentColor" stroke="none"></circle><circle cx="15" cy="12" r="1.6" fill="currentColor" stroke="none"></circle><circle cx="9" cy="18" r="1.6" fill="currentColor" stroke="none"></circle><circle cx="15" cy="18" r="1.6" fill="currentColor" stroke="none"></circle>',
  clock: '<circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path>',
  expand: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"></path>',
  plus: '<path d="M12 5v14M5 12h14"></path>',
  download: '<path d="M12 4v12M6 10l6 6 6-6M4 20h16"></path>',
  book: '<path d="M4 5a2 2 0 0 1 2-2h13v15H6a2 2 0 0 0-2 2V5Z"></path><path d="M4 20a2 2 0 0 0 2 2h13v-4"></path><path d="M9 7h6"></path>',
  "arrow-left": '<path d="M15 5l-7 7 7 7"></path>',
  "arrow-right": '<path d="M9 5l7 7-7 7"></path>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 2 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"></path>',
  speaker: '<path d="M4 9v6h4l5 4V5L8 9H4Z"></path><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"></path>',
  "speaker-off": '<path d="M4 9v6h4l5 4V5L8 9H4Z"></path><path d="M17 9l5 6M22 9l-5 6"></path>',
  play: '<path d="M7 4.5v15l12-7.5Z" fill="currentColor"></path>',
  stop: '<rect x="6" y="6" width="12" height="12" rx="1.5" fill="currentColor"></rect>',
  upload: '<path d="M12 16V4M6 10l6-6 6 6M4 20h16"></path>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"></path>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16v4Z"></path><path d="M13.5 6.5l4 4"></path>',
  refresh: '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6"></path>',
};

export function icon(name, size = 18, color = "currentColor", width = 2) {
  return `<svg class="icon" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="${color}" stroke-width="${width}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[name] || ""}</svg>`;
}

/** Icon and colour for an event in the feed. */
export function eventIcon(ev, size = 22) {
  switch (ev.kind) {
    case "boss": return icon("swords", size, "var(--boss)");
    case "death": return icon("skull", size, "var(--danger)");
    case "act": return icon("flag", size, "var(--gold)");
    case "level": return icon("up", size, ev.highlight ? "var(--gold)" : "var(--muted)");
    case "map": return icon("map", size, "var(--muted)");
    case "follow": case "reset": return icon("user", size, "var(--muted)");
    default: return icon("pin", size, "var(--muted)");
  }
}
