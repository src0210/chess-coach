import { api, h } from "./dom.js";

export const playerName = () => localStorage.getItem("coach.player") || "";
export const setPlayer = (name) => localStorage.setItem("coach.player", name);

const SAMPLE = `[Event "Paris Opera"]
[White "Paul Morphy"]
[Black "Duke Karl / Count Isouard"]
[Date "1858.11.02"]
[Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7
8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7
14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0`;

export async function gamesView() {
  const list = h("div", { class: "game-list" });
  let timer = null;
  let stopped = false;

  async function refresh() {
    clearTimeout(timer);
    const { games } = await api("games");
    if (stopped) return;
    list.replaceChildren(
      ...(games.length
        ? games.map((g) => gameRow(g, refresh))
        : [h("p", { class: "quiet" }, "No games yet. Paste one to get your first review.")]),
    );
    if (games.some((g) => g.status === "queued" || g.status === "running")) {
      timer = setTimeout(() => refresh().catch(() => {}), 1000);
    }
  }

  const element = h(
    "div",
    { class: "page games" },
    importForm(refresh),
    h("section", null, h("h2", null, "Your games"), list),
  );
  await refresh();
  return {
    element,
    stop: () => {
      stopped = true;
      clearTimeout(timer);
    },
  };
}

function importForm(refresh) {
  const name = h("input", { id: "player", required: true, value: playerName(), maxlength: 100 });
  const pgn = h("textarea", {
    id: "pgn",
    rows: 9,
    required: true,
    spellcheck: "false",
    placeholder: "1. e4 e5 2. Nf3 Nc6 ...",
  });
  const color = h(
    "select",
    { id: "color" },
    h("option", { value: "" }, "Match my name"),
    h("option", { value: "white" }, "White"),
    h("option", { value: "black" }, "Black"),
  );
  const file = h("input", {
    type: "file",
    id: "file",
    accept: ".pgn,text/plain",
    onchange: async () => {
      if (file.files[0]) pgn.value = await file.files[0].text();
    },
  });
  const message = h("p", { class: "error", role: "alert" });
  const button = h("button", { class: "primary" }, "Review");

  async function submit(event) {
    event.preventDefault();
    message.textContent = "";
    button.disabled = true;
    try {
      setPlayer(name.value.trim());
      const { games } = await api("games", {
        player: name.value.trim(),
        color: color.value || null,
        pgn: pgn.value,
      });
      pgn.value = file.value = "";
      if (games.length === 1) location.hash = `#/game/${games[0].id}`;
      else await refresh();
    } catch (error) {
      message.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  return h(
    "form",
    { class: "import", onsubmit: submit },
    h("h1", null, "Review a game"),
    h("label", { for: "player" }, "Your name in the game"),
    name,
    h("label", { for: "pgn" }, "PGN, one game or several"),
    pgn,
    h(
      "div",
      { class: "row" },
      h("label", { class: "file-button", for: "file" }, "Open a file", file),
      h(
        "button",
        {
          type: "button",
          onclick: () => {
            pgn.value = SAMPLE;
            name.value ||= "Paul Morphy";
            if (name.value !== "Paul Morphy") color.value = "white";
          },
        },
        "Use an example",
      ),
    ),
    h("label", { for: "color" }, "Side you played"),
    color,
    message,
    button,
  );
}

function gameRow(game, refresh) {
  const opponent = game.color === "white" ? game.black : game.white;
  const won = { "1-0": "white", "0-1": "black" }[game.result];
  const outcome =
    game.result === "1/2-1/2" ? "Draw" : won ? (won === game.color ? "Won" : "Lost") : "Unfinished";
  let status;
  if (game.status === "done") {
    status = h("span", { class: "score" }, h("b", null, game.accuracy ?? "–"), " accuracy");
  } else if (game.status === "failed") {
    status = h("span", { class: "error" }, game.error);
  } else {
    status = h("progress", { value: game.progress, max: 1, "aria-label": "Review progress" });
  }
  return h(
    "div",
    { class: "game-row" },
    h(
      "a",
      { href: `#/game/${game.id}` },
      h("span", { class: `side ${game.color}`, title: `${game.player} had ${game.color}` }),
      h(
        "span",
        { class: "who" },
        h("b", null, `${outcome} against ${opponent}`),
        h(
          "small",
          null,
          [game.player, game.opening, game.played_on].filter(Boolean).join(", "),
        ),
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
          if (!confirm(`Delete the game against ${opponent}?`)) return;
          await api(`games/${game.id}`, null, "DELETE");
          await refresh();
        },
      },
      "×",
    ),
  );
}
