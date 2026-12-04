// Player shapes ("sigils"). The hub gives every player a colour AND a shape, so two
// players are never told apart by colour alone. Paths are on a 24×24 grid.

export const SIGIL_PATHS = {
  circle: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18Z",
  diamond: "M12 2L22 12L12 22L2 12Z",
  triangle: "M12 3L22.5 20.5H1.5Z",
  square: "M4 4H20V20H4Z",
  hexagon: "M12 2L21 7V17L12 22L3 17V7Z",
  star: "M12 2.5l2.8 6.1 6.7.7-5 4.5 1.4 6.6L12 17l-5.9 3.4 1.4-6.6-5-4.5 6.7-.7Z",
};

/**
 * SVG markup for a player's shape.
 * @param {{sigil?: string, color?: string}} player
 * @param {number} size  pixel size
 * @param {{outline?: string, label?: string}} opts  outline colour (draws a ring so the
 *   shape stands out over a track), label (accessible name; omit = decorative)
 */
export function sigilSvg(player, size = 18, opts = {}) {
  const d = SIGIL_PATHS[player?.sigil] || SIGIL_PATHS.circle;
  const color = player?.color || "#a8997e";
  const stroke = opts.outline
    ? ` stroke="${opts.outline}" stroke-width="2.5" stroke-linejoin="round"` : "";
  const a11y = opts.label
    ? `role="img" aria-label="${opts.label.replace(/"/g, "&quot;")}"` : 'aria-hidden="true"';
  return `<svg class="sigil" width="${size}" height="${size}" viewBox="0 0 24 24" ${a11y}>` +
    `<path d="${d}" fill="${color}"${stroke}></path></svg>`;
}
