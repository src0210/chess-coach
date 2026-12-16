import { api, h, me } from "./dom.js";

export async function historyView() {
  const list = h("div", { class: "game-list" });
  let timer = null;
  let stopped = false;

  async function refresh() {
    clearTimeout(timer);
    const { games } = await api(`games?player=${encodeURIComponent(me())}`);
    if (stopped) return;
    list.replaceChildren(
      ...(games.length
        ? games.map((g) => gameRow(g, refresh))
        : [
            h(
              "p",
              null,
              "No games yet. Once you've played one, pick it here to go through it with the coach. ",
              h("a", { href: "#/play" }, "Play your first game"),
            ),
          ]),
    );
    if (games.some((g) => g.status === "queued" || g.status === "running"))
      timer = setTimeout(() => refresh().catch(() => {}), 1000);
  }

  await refresh();
  return {
    element: h(
      "div",
      { class: "page history" },
      h("h1", null, "Your games"),
      list,
      importForm(refresh),
    ),
    stop: () => {
      stopped = true;
      clearTimeout(timer);
    },
  };
}

// For games from elsewhere. Tucked away, because most people won't need it.
function importForm(refresh) {
  const pgn = h("textarea", { id: "pgn", rows: 6, required: true, spellcheck: "false" });
  const name = h("input", { id: "alias", value: me(), maxlength: 100 });
  const color = h(
    "select",
    { id: "color" },
    h("option", { value: "" }, "Work it out from my name"),
    h("option", { value: "white" }, "White"),
    h("option", { value: "black" }, "Black"),
  );
  const file = h("input", {
    type: "file",
    accept: ".pgn,text/plain",
    onchange: async () => {
      if (file.files[0]) pgn.value = await file.files[0].text();
    },
  });
  const message = h("p", { class: "error", role: "alert" });
  async function submit(event) {
    event.preventDefault();
    message.textContent = "";
    try {
      await api("games", {
        player: me(),
        name_in_game: name.value.trim() || null,
        color: color.value || null,
        pgn: pgn.value,
      });
      pgn.value = file.value = "";
      await refresh();
      scrollTo(0, 0);
    } catch (error) {
      message.textContent = error.message;
    }
  }
  return h(
    "details",
    { class: "import" },
    h("summary", null, "Bring in games from another site"),
    h(
      "form",
      { class: "card-form", onsubmit: submit },
      h(
        "p",
        { class: "quiet" },
        "Chess.com and Lichess let you download a game as a PGN file. Open it here, or paste its text.",
      ),
      h("label", { class: "file-button" }, "Open a file", file),
      h("label", { for: "pgn" }, "PGN text"),
      pgn,
      h("label", { for: "alias" }, "Your name on that site"),
      name,
      h("label", { for: "color" }, "Side you played"),
      color,
      message,
      h("button", { class: "primary" }, "Add to your games"),
    ),
  );
}

function gameRow(game, refresh) {
  const opponent = game.color === "white" ? game.black : game.white;
  const won = { "1-0": "white", "0-1": "black" }[game.result];
  const outcome =
    game.result === "1/2-1/2" ? "Drew with" : !won ? "Unfinished, against" : won === game.color ? "Beat" : "Lost to";
  let status;
  if (game.status === "done")
    status = h("span", { class: "score" }, h("b", null, game.move_rating ?? "–"), "/10");
  else if (game.status === "failed") status = h("span", { class: "error" }, game.error);
  else status = h("progress", { value: game.progress, max: 1, "aria-label": "Review progress" });
  return h(
    "div",
    { class: "game-row" },
    h(
      "a",
      { href: `#/game/${game.id}` },
      h("span", { class: `side ${game.color}`, title: `You had ${game.color}` }),
      h(
        "span",
        { class: "who" },
        h("b", null, `${outcome} ${opponent}`),
        h("small", null, [game.opening, game.played_on].filter(Boolean).join(", ")),
      ),
      status,
    ),
    h(
      "button",
      {
        class: "icon",
        "aria-label": `Delete the game against ${opponent}`,
        title: "Delete",
        onclick: async () => {
          if (!confirm(`Delete the game against ${opponent}? Your rating stays the same.`)) return;
          await api(`games/${game.id}`, null, "DELETE");
          await refresh();
        },
      },
      "×",
    ),
  );
}
