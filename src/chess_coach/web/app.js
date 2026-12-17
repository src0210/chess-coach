import { h, me } from "./dom.js";
import { friendBoardView, friendsView } from "./friends.js";
import { historyView } from "./history.js";
import { homeView, welcomeView } from "./home.js";
import { chooseView, playView } from "./play.js";
import { profileView } from "./profile.js";
import { reviewView } from "./review.js";
import { settingsView } from "./settings.js";
import { skillsView, skillView } from "./skills.js";

const view = document.getElementById("view");
let cleanup = null;
let visit = 0;

// page -> [builder, the menu item it belongs to]
const PAGES = {
  "": [homeView, null],
  play: [(id) => (id ? playView(id) : chooseView()), "play"],
  friends: [(page) => (page === "board" ? friendBoardView() : friendsView()), "friends"],
  history: [historyView, "history"],
  game: [reviewView, "history"],
  profile: [profileView, "profile"],
  skills: [(key) => (key ? skillView(key) : skillsView()), "skills"],
  settings: [settingsView, "settings"],
};

async function route() {
  const mine = ++visit;
  cleanup?.();
  cleanup = null;
  const [page, ...rest] = location.hash.replace(/^#\/?/, "").split("/");
  const [build, section] = PAGES[page] || PAGES[""];
  for (const link of document.querySelectorAll("[data-nav]")) {
    link.toggleAttribute("aria-current", link.dataset.nav === section);
  }
  try {
    const { element, stop } = await (me() ? build(...rest) : welcomeView());
    if (mine !== visit) return stop?.(); // the user has moved on
    view.replaceChildren(element);
    scrollTo(0, 0);
    cleanup = stop;
  } catch (error) {
    if (mine !== visit) return;
    view.replaceChildren(
      h(
        "div",
        { class: "page" },
        h("p", { class: "error", role: "alert" }, error.message),
        h("p", null, h("a", { href: "#/" }, "Back to the menu")),
      ),
    );
  }
}

addEventListener("hashchange", route);
route();
