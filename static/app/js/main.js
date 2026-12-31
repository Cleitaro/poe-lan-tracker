// Entry point: picks the view from the address, redraws it when data changes,
// and updates running timers once a second.

import { connect, subscribe } from "./store.js";
import { currentRoute, onRouteChange } from "./router.js";
import { tickLive } from "./live.js";
import { setSoundView } from "./screen-sound.js";
import "./ui/sound-control.js";
import * as desktop from "./views/desktop.js";
import * as tv from "./views/tv.js";
import * as player from "./views/player.js";
import * as phone from "./views/phone.js";
import * as guide from "./views/guide.js";
import * as guideEdit from "./views/guide-edit.js";
import * as map from "./views/map.js";
import * as mapEdit from "./views/map-edit.js";

const VIEWS = { desktop, tv, player, phone, guide, guideEdit, map, mapEdit };
const TITLES = { desktop: "Exile LAN Tracker", tv: "Exile LAN · TV", phone: "Exile LAN",
  guide: "Leveling guide · Exile LAN", guideEdit: "Leveling guides · Exile LAN",
  map: "World map · Exile LAN", mapEdit: "Map editor · Exile LAN" };
const root = document.getElementById("app");
// Phones (and narrow windows) get the 4-tab phone layout instead of the desktop dashboard.
const narrow = matchMedia("(max-width: 700px)");
let route = currentRoute();

function draw() {
  const view = route.view === "desktop" && narrow.matches ? "phone" : route.view;
  document.body.className = `view-${view}` + (narrow.matches ? " is-narrow" : "") +
    (document.body.classList.contains("offline") ? " offline" : "");
  document.title = view === "player" ? `${route.name} · Exile LAN`
    : view === "guide" && route.name ? `${route.name} · Leveling guide` : TITLES[view];
  setSoundView(view);
  VIEWS[view].render(root, route);
  tickLive(document);
}
narrow.addEventListener("change", () => draw());

// Never redraw while a mouse button or finger is down: the click would land on a
// replaced element and be lost. Redraw right after release instead.
let held = false, waiting = false;
addEventListener("pointerdown", () => { held = true; }, true);
const release = () => { held = false; if (waiting) { waiting = false; draw(); } };
addEventListener("pointerup", () => setTimeout(release, 0), true);
addEventListener("pointercancel", release, true);
const drawSoon = () => { if (held) waiting = true; else draw(); };

onRouteChange((r) => { route = r; draw(); scrollTo(0, 0); });
subscribe(drawSoon);
setInterval(() => tickLive(document), 1000);
draw();
connect();
