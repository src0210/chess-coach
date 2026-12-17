import { Board, piecesOf, playUci } from "./board.js";
import { api, avatar, badge, CLASSES, coachSays, h, me, pace, PACES, rating, wait } from "./dom.js";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

export async function chooseView() {
  const [{ bots }, player] = await Promise.all([
    api("bots"),
    api(`player?name=${encodeURIComponent(me())}`),
  ]);
  // Start on the opponent closest to the player's own level.
  let chosen = bots.reduce((a, b) =>
    Math.abs(b.rating - player.rating) < Math.abs(a.rating - player.rating) ? b : a,
  );
  const detail = h("section", { class: "bot-detail", "aria-live": "polite" });
  const cards = bots.map((bot) =>
    h(
      "button",
      { class: "bot-card", onclick: () => pick(bot) },
      avatar(bot),
      h("b", null, bot.name),
      h("small", null, bot.rating),
    ),
  );
  const side = (value, label) =>
    h("label", null, h("input", { type: "radio", name: "side", value, checked: value === "random" }), label);
  const sides = h(
    "fieldset",
    { class: "sides" },
    h("legend", null, "Your side"),
    side("white", "White"),
    side("random", "Random"),
    side("black", "Black"),
  );
  const coached = h("input", { type: "checkbox" });
  const message = h("p", { class: "error", role: "alert" });
  const start = h("button", { class: "primary", onclick: begin });

  function pick(bot) {
    select(bot);
    detail.scrollIntoView({ block: "nearest", behavior: "smooth" }); // on a phone it is off screen
  }

  function select(bot) {
    chosen = bot;
    cards.forEach((card, i) => card.setAttribute("aria-pressed", String(bots[i] === bot)));
    start.textContent = `Play ${bot.name}`;
    detail.replaceChildren(
      avatar(bot),
      h("h2", null, bot.name, h("span", { class: "quiet" }, ` ${bot.rating}`)),
      h("p", { class: "tagline" }, bot.tagline),
      h("p", null, bot.bio),
      h("p", { class: "quiet" }, `Style: ${bot.style.toLowerCase()}`),
      sides,
      h(
        "label",
        { class: "check" },
        coached,
        h("span", null, "Coach me as I play", h("small", null, "Comments on each move. Not rated.")),
      ),
      message,
      start,
    );
  }

  async function begin() {
    start.disabled = true;
    try {
      const game = await api("play", {
        player: me(),
        bot: chosen.id,
        color: sides.querySelector(":checked").value,
        coached: coached.checked,
      });
      sessionStorage.setItem("coach.hello", game.id);
      location.hash = `#/play/${game.id}`;
    } catch (error) {
      message.textContent = error.message;
      start.disabled = false;
    }
  }
  select(chosen);
  return {
    element: h(
      "div",
      { class: "page choose" },
      h("div", null, h("h1", null, "Choose an opponent"), h("div", { class: "bot-grid" }, cards)),
      detail,
    ),
  };
}

export async function playView(id) {
  let game = await api(`play/${id}`);
  const { bot, color } = game;
  const steps = [{ fen: START, uci: null, san: null }]; // every position so far
  for (const uci of game.moves) push(uci);
  let looking = steps.length - 1; // which position is on the board
  let thinking = false;
  let stopped = false;

  let premove = null; // a move lined up while the bot thinks

  const board = new Board({ onMove, onPremove });
  if (color === "black") board.flip();
  const isNew = sessionStorage.getItem("coach.hello") === String(game.id);
  sessionStorage.removeItem("coach.hello");
  const speech = h("p", { class: "speech", "aria-live": "polite" }, isNew ? bot.greeting : "Your turn.");
  const advice = h("section", { class: "coach", "aria-live": "polite" });
  const list = h("ol", { class: "moves" });
  const status = h("p", { class: "status", role: "status" });
  const outcome = h("section", { class: "outcome" });
  const actions = h("div", { class: "row" });
  const taken = { top: h("div", { class: "taken" }), bottom: h("div", { class: "taken" }) };

  function push(uci) {
    const step = playUci(steps.at(-1).fen, uci);
    if (step) steps.push(step);
    return step;
  }

  function onPremove(uci) {
    premove = uci;
    draw();
  }

  // Bots answer quickly when a move is obvious and take longer when there's a choice.
  function thinkingTime() {
    if (!PACES[pace()][1]) return 450;
    const took = steps.at(-1).san.includes("x");
    if (took || steps.length < 8) return 700 + Math.random() * 700;
    return 1300 + Math.random() * 2400;
  }

  async function onMove(uci) {
    const before = steps.at(-1).fen;
    const ply = steps.length - 1;
    if (!push(uci)) return;
    looking = steps.length - 1;
    thinking = true;
    draw();
    if (game.coached) advise(before, uci);
    try {
      const [next] = await Promise.all([api(`play/${game.id}/move`, { move: uci, ply }), wait(thinkingTime())]);
      game = next;
    } catch (error) {
      if (stopped) return;
      speech.textContent = error.message;
      if (error.status === 409) return dispatchEvent(new HashChangeEvent("hashchange"));
      steps.length = ply + 1; // the move didn't reach the server, so take it back
    }
    if (stopped) return;
    thinking = false;
    if (game.moves.length >= steps.length) push(game.moves[steps.length - 1]);
    looking = steps.length - 1;
    if (game.said) speech.textContent = game.said;
    const ready = premove;
    premove = null;
    draw();
    if (!ready || game.result) return;
    if (!playUci(steps.at(-1).fen, ready)) {
      status.textContent = "Your premove isn't possible any more. Your move.";
      return;
    }
    await wait(300); // let the bot's move be seen first
    if (!stopped && !thinking && looking === steps.length - 1) onMove(ready);
  }

  async function advise(fen, move) {
    advice.replaceChildren(...coachSays(h("p", { class: "quiet" }, "Let me see.")));
    try {
      const r = await api("try", { fen, move, voice: color });
      if (stopped) return;
      advice.replaceChildren(
        ...coachSays(
          h("h2", null, badge(r.class), r.san, h("span", { class: `kind t-${r.class}` }, CLASSES[r.class][1]), rating(r.rating)),
          h("p", null, r.comment),
        ),
      );
    } catch {
      advice.replaceChildren();
    }
  }

  async function resign() {
    const early = steps.length < 3;
    if (!confirm(early ? "Leave this game? Nothing is recorded yet." : `Resign against ${bot.name}?`)) return;
    try {
      const next = await api(`play/${game.id}/resign`, {});
      if (stopped) return;
      if (next.cancelled) return void (location.hash = "#/play");
      game = next;
      speech.textContent = game.said;
      draw();
    } catch (error) {
      speech.textContent = error.message;
    }
  }

  function look(at) {
    looking = Math.max(0, Math.min(steps.length - 1, at));
    draw();
  }

  function draw() {
    const here = steps[looking];
    const latest = looking === steps.length - 1;
    const turn = here.fen.split(" ")[1] === color[0];
    const waiting = latest && !turn && !game.result;
    board.show({
      fen: here.fen,
      last: here.uci,
      play: latest && turn && !thinking && !game.result,
      waiting: waiting && color[0],
      premove: waiting && premove,
    });
    drawTaken(here.fen);
    if (game.result) status.textContent = "";
    else if (!latest) status.textContent = "Looking back. Press the right arrow to return to the game.";
    else if (premove) status.textContent = "Premove ready. Click the board to call it off.";
    else status.textContent = thinking || !turn ? `${bot.name} is thinking. You can line up your next move.` : "Your move.";
    const rows = [];
    steps.slice(1).forEach((step, i) => {
      if (i % 2 === 0) rows.push(h("li", null, h("span", { class: "number" }, `${i / 2 + 1}.`)));
      rows.at(-1).append(
        h(
          "button",
          { class: "move", "aria-current": looking === i + 1 && "true", onclick: () => look(i + 1) },
          step.san,
        ),
      );
    });
    list.replaceChildren(...rows);
    list.hidden = !rows.length;
    if (latest) list.scrollTop = list.scrollHeight;
    advice.hidden = !game.coached || !advice.childNodes.length;
    outcome.hidden = !game.result;
    if (game.result) drawOutcome();
    actions.replaceChildren(
      ...(game.result
        ? []
        : [h("button", { onclick: resign }, steps.length < 3 ? "Leave game" : "Resign")]),
      h("button", { onclick: () => board.flip() }, "Flip board"),
    );
  }

  // Captured pieces, and who is ahead.
  function drawTaken(fen) {
    const VALUE = { P: 1, N: 3, B: 3, R: 5, Q: 9, K: 0 };
    const FULL = { P: 8, N: 2, B: 2, R: 2, Q: 1 };
    const left = Object.values(piecesOf(fen));
    const lost = (side) =>
      ["Q", "R", "B", "N", "P"].flatMap((p) =>
        Array(Math.max(0, FULL[p] - left.filter((x) => x === side + p).length)).fill(side + p),
      );
    const total = (side) => left.filter((x) => x[0] === side).reduce((n, x) => n + VALUE[x[1]], 0);
    const show = (node, side) => {
      const other = side === "w" ? "b" : "w";
      const lead = total(side) - total(other);
      node.replaceChildren(
        ...lost(other).map((p) => h("img", { src: `pieces/${p}.svg`, alt: "" })),
        lead > 0 ? `+${lead}` : "",
      );
    };
    show(taken.bottom, color[0]);
    show(taken.top, color[0] === "w" ? "b" : "w");
  }

  function drawOutcome() {
    const title = game.score === 1 ? `You beat ${bot.name}` : game.score === 0 ? `${bot.name} wins` : "A draw";
    const change = game.rating && game.rating.after - game.rating.before;
    outcome.replaceChildren(
      h("h2", null, title),
      h("p", { class: "quiet" }, `${game.reason[0].toUpperCase()}${game.reason.slice(1)}.`),
      game.rating
        ? h(
            "p",
            { class: "new-rating" },
            h("b", null, game.rating.after),
            h("span", { class: change >= 0 ? "up" : "down" }, ` ${change >= 0 ? "+" : "−"}${Math.abs(change)}`),
            " rating",
          )
        : h("p", null, "Coached games don't change your rating."),
      h(
        "div",
        { class: "row" },
        game.game_id && h("a", { class: "button primary", href: `#/game/${game.game_id}` }, "Go through it with the coach"),
        h("a", { class: "button", href: "#/play" }, "Play again"),
      ),
    );
  }

  function onKey(event) {
    if (event.target.closest?.("input, textarea, select") || event.metaKey || event.ctrlKey) return;
    if (event.key === "ArrowLeft") look(looking - 1);
    else if (event.key === "ArrowRight") look(looking + 1);
    else return;
    event.preventDefault();
  }
  addEventListener("keydown", onKey);
  draw();
  return {
    element: h(
      "div",
      { class: "review playing" },
      h(
        "div",
        { class: "board-side" },
        h("div", { class: "seat" }, h("b", null, bot.name), h("span", { class: "quiet" }, bot.rating), taken.top),
        board.element,
        h("div", { class: "seat" }, h("b", null, game.player), taken.bottom),
      ),
      h(
        "div",
        { class: "panel" },
        h("div", { class: "opponent" }, avatar(bot), speech),
        status,
        outcome,
        advice,
        list,
        actions,
      ),
    ),
    stop: () => {
      stopped = true;
      removeEventListener("keydown", onKey);
    },
  };
}
