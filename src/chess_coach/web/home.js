import { api, avatar, h, me, setMe } from "./dom.js";

const enc = encodeURIComponent;

export function levelPicker(levels, current) {
  const entries = Object.entries(levels);
  const nearest =
    current &&
    entries.reduce((a, b) => (Math.abs(b[1] - current) < Math.abs(a[1] - current) ? b : a))[1];
  return h(
    "select",
    { id: "level" },
    entries.map(([name, value]) =>
      h("option", { value, selected: value === (nearest || 800) }, `${name} (about ${value} on Chess.com)`),
    ),
  );
}

// First visit: who are you, and roughly how strong?
export async function welcomeView() {
  const { levels } = await api("player?name=new");
  const name = h("input", { id: "name", required: true, maxlength: 100, autocomplete: "nickname" });
  const level = levelPicker(levels);
  const message = h("p", { class: "error", role: "alert" });
  async function start(event) {
    event.preventDefault();
    const chosen = name.value.trim();
    if (!chosen) return;
    try {
      // Someone who has been here before keeps the level they set.
      const known = await api(`player?name=${enc(chosen)}`);
      if (known.start_rating === null)
        await api("player", { name: chosen, start_rating: Number(level.value) }, "PUT");
      setMe(chosen);
      dispatchEvent(new HashChangeEvent("hashchange"));
    } catch (error) {
      message.textContent = error.message;
    }
  }
  return {
    element: h(
      "form",
      { class: "page card-form", onsubmit: start },
      h("h1", null, "Welcome"),
      h("p", { class: "quiet" }, "Play the bots, then go through your games with a coach."),
      h("label", { for: "name" }, "What should we call you?"),
      name,
      h("label", { for: "level" }, "How would you describe your chess?"),
      level,
      h("p", { class: "quiet small" }, "This is only a starting point. Your rating moves as you play."),
      message,
      h("button", { class: "primary" }, "Start"),
    ),
  };
}

export async function homeView() {
  const [player, { games }] = await Promise.all([
    api(`player?name=${enc(me())}`),
    api(`games?player=${enc(me())}`),
  ]);
  const waiting = player.unfinished[0];
  const item = (href, title, text, piece) =>
    h(
      "a",
      { class: "menu-item", href },
      h("img", { src: `pieces/${piece}.svg`, alt: "" }),
      h("span", null, h("b", null, title), h("small", null, text)),
    );
  return {
    element: h(
      "div",
      { class: "page home" },
      h(
        "div",
        { class: "home-head" },
        h("h1", null, `Hello, ${player.name}`),
        h(
          "p",
          { class: "quiet" },
          `Rating ${player.rating}`,
          player.provisional ? ", still settling" : `, give or take ${player.range}`,
        ),
      ),
      waiting &&
        h(
          "a",
          { class: "resume", href: `#/play/${waiting.id}` },
          avatar(waiting.bot),
          h(
            "span",
            null,
            h("b", null, `Carry on against ${waiting.bot.name}`),
            h("small", null, `Move ${Math.floor(waiting.moves.length / 2) + 1}, and it's your turn`),
          ),
        ),
      player.start_rating === null &&
        h("p", { class: "notice" }, "We don't know your level yet, so ratings are a guess. ", h("a", { href: "#/settings" }, "Set your starting level")),
      h(
        "nav",
        { class: "menu", "aria-label": "Menu" },
        item("#/play", "Play a game", "Nine opponents, from first-timer to expert", "wQ"),
        item(
          "#/history",
          "Your games",
          games.length ? `${games.length} to look back on with the coach` : "They appear here once you've played",
          "wR",
        ),
        item("#/skills", "Skills", "Practise what your games say you need", "wN"),
        item("#/profile", "Profile", "Your rating, strengths and openings", "wK"),
        item("#/friends", "Friends", "Share a screen and play each other", "wB"),
        item("#/settings", "Settings", "Name, playback speed and hints", "wP"),
      ),
    ),
  };
}
