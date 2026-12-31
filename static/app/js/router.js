// Which view to show, from the address:
//   /                 desktop dashboard (phone layout on small screens: Players tab)
//   /race /endgame /events   phone tabs (the desktop dashboard on a big screen)
//   /tv               TV view
//   /player/<name>    one player's detail page
//   /guide            leveling guide: pick the player to follow (remembered)
//   /guide/<name>     leveling guide for that player's current act
//   /guide/edit       guide editor (?player=<name>)
//   /map              world map: where everyone is (Path of Exile 2)
//   /map/edit         world map editor (hub started with --edit-maps)
// Links marked data-link change view without reloading the page.

export function currentRoute() {
  const path = location.pathname.replace(/\/+$/, "") || "/";
  if (path === "/tv") return { view: "tv" };
  if (path === "/guide") return { view: "guide", name: null };
  if (path === "/guide/edit") return { view: "guideEdit", name: new URLSearchParams(location.search).get("player") };
  if (path === "/map") return { view: "map" };
  if (path === "/map/edit") return { view: "mapEdit" };
  const g = path.match(/^\/guide\/(.+)$/);
  if (g) return { view: "guide", name: decodeURIComponent(g[1]) };
  const m = path.match(/^\/player\/(.+)$/);
  if (m) return { view: "player", name: decodeURIComponent(m[1]) };
  const tab = { "/race": "race", "/endgame": "endgame", "/events": "events" }[path] || "players";
  return { view: "desktop", tab };
}

const listeners = new Set();
export const onRouteChange = (fn) => listeners.add(fn);

export function navigate(href, { replace = false } = {}) {
  if (href === location.pathname + location.search) return;
  history[replace ? "replaceState" : "pushState"](null, "", href);
  for (const fn of listeners) fn(currentRoute());
}

export const playerHref = (name) => `/player/${encodeURIComponent(name)}`;
export const guideHref = (name) => `/guide/${encodeURIComponent(name)}`;
export const guideEditHref = (name) => `/guide/edit${name ? `?player=${encodeURIComponent(name)}` : ""}`;

addEventListener("popstate", () => { for (const fn of listeners) fn(currentRoute()); });
document.addEventListener("click", (e) => {
  const a = e.target.closest("a[data-link]");
  if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
  e.preventDefault();
  navigate(a.getAttribute("href"));
});
