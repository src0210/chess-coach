import { h } from "./dom.js";
import { gamesView } from "./games.js";
import { profileView } from "./profile.js";
import { reviewView } from "./review.js";

const view = document.getElementById("view");
let cleanup = null;
let visit = 0;

async function route() {
  const mine = ++visit;
  cleanup?.();
  cleanup = null;
  const [page, id, ply] = location.hash.replace(/^#\/?/, "").split("/");
  for (const link of document.querySelectorAll("[data-nav]")) {
    const current = link.dataset.nav === (page === "profile" ? "profile" : "games");
    link.toggleAttribute("aria-current", current);
  }
  try {
    const build =
      page === "game" ? reviewView(id, ply) : page === "profile" ? profileView() : gamesView();
    const { element, stop } = await build;
    if (mine !== visit) return stop?.(); // the user has moved on
    view.replaceChildren(element);
    cleanup = stop;
  } catch (error) {
    if (mine !== visit) return;
    view.replaceChildren(
      h("div", { class: "page" }, h("p", { class: "error", role: "alert" }, error.message)),
    );
  }
}

addEventListener("hashchange", route);
route();
