import { Board, playUci } from "./board.js";
import {
  api, badge, CLASSES, coachSays, h, plural, rating, setShowBest, showBest, speed, SPEEDS, svg, wait,
} from "./dom.js";

const ERRORS = ["inaccuracy", "mistake", "miss", "blunder"];

export async function reviewView(id, startPly, mode) {
  const game = await api(`games/${id}`);
  if (game.status === "done") return review(game, Number(startPly) || 0, mode === "retry");
  return waiting(game);
}

function waiting(game) {
  const bar = h("progress", { value: game.progress, max: 1, "aria-label": "Review progress" });
  const text = h("p", null, "I'm going through your game. Give me a moment.");
  let timer = null;
  let stopped = false;
  async function poll() {
    const { status, progress, error } = await api(`games/${game.id}`);
    if (stopped) return;
    if (status === "done") return dispatchEvent(new HashChangeEvent("hashchange"));
    if (status === "failed") {
      bar.remove();
      text.className = "error";
      text.textContent = error;
      return;
    }
    bar.value = progress;
    timer = setTimeout(() => poll().catch(() => {}), 700);
  }
  poll().catch(() => {});
  return {
    element: h(
      "div",
      { class: "page waiting" },
      h("h1", null, `${game.white} against ${game.black}`),
      h("section", { class: "coach" }, coachSays(text, bar)),
    ),
    stop: () => {
      stopped = true;
      clearTimeout(timer);
    },
  };
}

const scoreText = ({ cp, mate }) => {
  if (mate === 0) return "#";
  if (mate !== null && mate !== undefined) return `${mate < 0 ? "-" : ""}M${Math.abs(mate)}`;
  return (cp >= 0 ? "+" : "") + (cp / 100).toFixed(1);
};

function review(game, startPly, startWithRetry) {
  const { review: data } = game;
  const { moves, positions, key_moments: keys } = data;
  const board = new Board({ onMove });
  if (game.color === "black") board.flip();

  let ply = Math.min(startPly, moves.length);
  let preview = null; // {line, step} while looking at an engine line
  let branch = []; // moves the user tries from here: {before, fen, uci, san, result}
  let retry = null; // {ply, result, busy} while the user looks for a better move
  let playing = null; // identifies the current playback, so a new one stops the old

  const evalFill = h("div", { class: "eval-fill" });
  const evalText = h("span", { class: "eval-text" });
  const evalBar = h("div", { class: "eval-bar", role: "img" }, evalFill, evalText);
  const coach = h("section", { class: "coach", "aria-live": "polite" });
  const lines = h("section", { class: "lines" });
  const players = h("div", { class: "players" }); // only on the summary, to keep moves in view
  const list = moveList();
  const graph = graphView();
  const playButton = h("button", { onclick: togglePlay, class: "play" }, "Play");
  const controls = h(
    "div",
    { class: "controls" },
    h("button", { onclick: () => jump(0), "aria-label": "First position" }, "⏮"),
    h("button", { onclick: () => step(-1), "aria-label": "Previous move" }, "◀"),
    playButton,
    h("button", { onclick: () => step(1), "aria-label": "Next move" }, "▶"),
    h("button", { onclick: () => jump(moves.length), "aria-label": "Last position" }, "⏭"),
    h("button", { onclick: flip, "aria-label": "Flip the board" }, "⇅"),
  );
  const previousKey = h("button", { onclick: () => toKey(-1), "aria-label": "Previous key moment" }, "◀");
  const nextKey = h("button", { class: "primary", onclick: () => toKey(1) });
  const bestToggle = h("input", {
    type: "checkbox",
    checked: showBest(),
    onchange: () => {
      setShowBest(bestToggle.checked);
      draw();
    },
  });

  // Where the board is now, whether in the game, an engine line or the user's own moves.
  const current = () => {
    if (branch.length) return branch.at(-1);
    if (preview) return { fen: preview.line.fens[preview.step], uci: preview.line.moves[preview.step] };
    return { fen: positions[ply].fen, uci: moves[ply - 1]?.uci };
  };

  function flip() {
    board.flip();
    evalBar.classList.toggle("flipped", board.flipped);
  }

  function go(target) {
    ply = Math.max(0, Math.min(moves.length, target));
    preview = retry = null;
    branch = [];
    history.replaceState(null, "", `#/game/${game.id}/${ply}`);
    draw();
  }

  function jump(target) {
    stopPlaying();
    go(target);
  }

  function step(by) {
    stopPlaying();
    if (branch.length) {
      if (by < 0) branch.pop();
      draw();
    } else if (preview) {
      preview.step = Math.max(0, Math.min(preview.line.fens.length - 1, preview.step + by));
      draw();
    } else go(ply + by);
  }

  // Plays the moves in between, so the user sees how the game got there.
  async function toKey(direction) {
    const from = ply;
    const target =
      direction > 0 ? keys.find((k) => k.ply > from) : keys.findLast((k) => k.ply < from);
    if (!target) return jump(0);
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (direction < 0 || still) return jump(target.ply);
    stopPlaying();
    const run = (playing = {});
    const pause = Math.max(260, Math.min(480, 3600 / (target.ply - from)));
    for (let at = from + 1; at <= target.ply; at++) {
      go(at);
      if (at < target.ply) await wait(pause);
      if (playing !== run) return;
    }
    playing = null;
  }

  async function togglePlay() {
    if (playing) return stopPlaying();
    if (ply === moves.length) go(0);
    const run = (playing = {});
    playButton.textContent = "Pause";
    while (ply < moves.length) {
      await wait(SPEEDS[speed()][1]);
      if (playing !== run) return;
      go(ply + 1);
    }
    stopPlaying();
  }

  function stopPlaying() {
    playing = null;
    playButton.textContent = "Play";
  }

  // The user moved a piece: either an answer in a retry, or the start of a tangent.
  async function onMove(uci) {
    stopPlaying();
    if (retry) return tryMove(uci);
    if (!branch.length && !preview && moves[ply]?.uci === uci) return go(ply + 1);
    const before = current().fen;
    const entry = { ...playUci(before, uci), before, result: null };
    branch.push(entry);
    draw();
    try {
      entry.result = await api("try", { fen: before, move: uci, voice: game.color });
    } catch (error) {
      entry.error = error.message;
    }
    if (branch.at(-1) === entry) draw();
  }

  async function tryMove(uci) {
    const attempt = retry;
    const before = positions[attempt.ply - 1].fen;
    Object.assign(attempt, { busy: true, fen: playUci(before, uci).fen, uci });
    draw();
    try {
      attempt.result = await api("try", { fen: before, move: uci, voice: game.color });
    } catch (error) {
      attempt.error = error.message;
    }
    attempt.busy = false;
    if (retry === attempt) draw();
  }

  function startRetry() {
    stopPlaying();
    preview = null;
    branch = [];
    retry = { ply, result: null, busy: false };
    draw();
  }

  function openLine(line, at) {
    stopPlaying();
    retry = null;
    branch = [];
    preview = { line, step: at };
    draw();
  }

  // The move that should have been played. If it was the same piece, the arrow starts
  // from where that piece is now.
  function betterArrow(record) {
    if (!showBest() || !record?.best_uci || !ERRORS.includes(record.class)) return null;
    const [from, to] = [record.best_uci.slice(0, 2), record.best_uci.slice(2, 4)];
    const start = from === record.uci.slice(0, 2) ? record.uci.slice(2, 4) : from;
    return start === to ? null : start + to;
  }

  // The position whose score and best moves are on show. Null while it is being worked out.
  function analysis() {
    if (retry) return positions[retry.ply - 1];
    if (branch.length) return branch.at(-1).result?.position || null;
    return positions[ply];
  }

  function draw() {
    const move = moves[ply - 1];
    const here = analysis();
    if (retry) {
      board.show(
        retry.fen
          ? { fen: retry.fen, last: retry.uci }
          : { fen: positions[retry.ply - 1].fen, last: moves[retry.ply - 2]?.uci, play: true },
      );
    } else {
      const { fen, uci } = current();
      const result = branch.at(-1)?.result;
      const kind = branch.length ? result?.class : !preview && move?.class;
      const better = branch.length ? betterArrow(result) : preview ? null : betterArrow(move);
      board.show({
        fen,
        last: uci,
        play: true,
        mark: kind && uci && { square: uci.slice(2, 4), kind },
        // After an error, what should have been played matters more than what's next.
        arrow: showBest() && !better && !preview ? here?.lines[0]?.moves[0] : null,
        better,
      });
    }
    const shown = preview && !branch.length ? preview.line : here;
    if (shown) {
      evalFill.style.height = `${shown.white_win}%`;
      evalText.textContent = scoreText(shown);
      evalText.className = `eval-text ${shown.white_win >= 50 ? "for-white" : "for-black"}`;
      evalBar.setAttribute("aria-label", `White's winning chances ${Math.round(shown.white_win)}%`);
    }
    drawCoach(move);
    drawLines(here);
    list.mark(ply);
    graph.mark(ply);
    players.hidden = ply > 0 || branch.length > 0 || Boolean(preview);
    const next = keys.find((k) => k.ply > ply);
    nextKey.textContent = next ? "Next key moment" : "Back to the start";
    previousKey.disabled = ply === 0;
  }

  const backButton = () => h("button", { onclick: () => go(ply) }, "Back to the game");

  const heading = (r, label) =>
    h(
      "h2",
      null,
      badge(r.class),
      label,
      h("span", { class: `kind t-${r.class}` }, CLASSES[r.class][1]),
      rating(r.rating),
    );

  const say = (...content) => coach.replaceChildren(...coachSays(content.flat().filter(Boolean)));

  function drawCoach(move) {
    coach.classList.toggle("aside", branch.length > 0 || Boolean(preview) || Boolean(retry));
    if (retry) return drawRetry();
    if (branch.length) return drawBranch();
    if (preview) {
      say(
        h("p", { class: "moment" }, "Engine line"),
        h("h2", null, preview.line.san[preview.step]),
        h("p", null, "Step through with the arrows, or move a piece to try something else."),
        h("div", { class: "row" }, backButton()),
      );
      return;
    }
    const index = keys.findIndex((k) => k.ply === ply);
    const key = keys[index];
    const moment =
      key && h("p", { class: "moment" }, key.title, h("span", null, `${index + 1} of ${keys.length}`));
    if (!move) {
      say(
        h("p", { class: "moment" }, "The start", h("span", null, plural(keys.length, "key moment"))),
        h("h2", null, data.opening ? data.opening.name : "The game begins"),
        h("p", null, data.greeting),
        h("p", { class: "quiet" }, "Want to try something? Move any piece, at any point."),
      );
      return;
    }
    const dots = move.color === "white" ? "." : "...";
    const mine = move.color === game.color;
    const line = positions[ply - 1].lines[0];
    const better = betterArrow(move);
    say(
      ...[
        moment,
        heading(move, `${move.number}${dots}${move.san}`),
        h("p", null, move.comment),
        better && h("p", { class: "quiet" }, h("span", { class: "swatch" }), `The green arrow shows ${move.best}.`),
        ply === moves.length
          ? h("p", null, data.farewell)
          : key?.text && h("p", { class: "quiet" }, key.text),
        ERRORS.includes(move.class) &&
          h(
            "div",
            { class: "row" },
            h("button", { onclick: startRetry }, mine ? "Find a better move" : "Find their better move"),
            line && h("button", { onclick: () => openLine(line, 0) }, `Play out ${line.san[0]}`),
          ),
      ].filter(Boolean),
    );
  }

  function drawBranch() {
    const { san, result, error } = branch.at(-1);
    say(
      h("p", { class: "moment" }, "Your own line", h("span", null, branch.map((b) => b.san).join(" "))),
      result ? heading(result, san) : h("h2", null, san),
      h("p", null, result ? result.comment : error || "Let me see."),
      h(
        "div",
        { class: "row" },
        h("button", { onclick: () => step(-1) }, "Take back"),
        backButton(),
      ),
    );
  }

  function drawRetry() {
    const { result, busy, error } = retry;
    const played = moves[retry.ply - 1];
    const back = h("button", { onclick: () => go(retry.ply) }, "Back to the game");
    const label = h("p", { class: "moment" }, "Try again");
    if (!result) {
      const side = played.color === "white" ? "White" : "Black";
      say(
        label,
        h("h2", null, `Find something better than ${played.san}`),
        h("p", null, busy ? "Checking your move." : error || `${side} to move.`),
        h("div", { class: "row" }, back),
      );
      return;
    }
    const best = result.best === result.san;
    const verdict = best ? "Yes, that's the one!" : result.good ? "I like it, that works well." : "Not quite.";
    const detail = result.good
      ? "It keeps the winning chances on the board."
      : result.allowed[0]
        ? `The problem: ${result.allowed[0].text}.`
        : `It still gives up ${Math.round(result.loss)} points of winning chances.`;
    say(
      label,
      heading(result, result.san),
      h("p", null, `${verdict} ${detail}`),
      h("div", { class: "row" }, !result.good && h("button", { onclick: again }, "Try again"), back),
    );
  }

  function again() {
    retry = { ply: retry.ply, result: null, busy: false };
    draw();
  }

  function drawLines(here) {
    if (retry) return lines.replaceChildren();
    if (!here) return; // keep the old lines until the new ones arrive
    const turn = here.fen.split(" ")[1] === "w" ? "White" : "Black";
    lines.replaceChildren(
      h(
        "div",
        { class: "lines-head" },
        h("h3", null, here.lines.length ? `Best moves for ${turn}` : "The game is over"),
        h("label", { class: "check" }, bestToggle, "On the board"),
      ),
      ...here.lines.map((line, rank) =>
        h(
          "div",
          { class: "line" },
          h(
            "span",
            { class: `line-score ${line.white_win >= 50 ? "for-white" : "for-black"}` },
            scoreText(line),
          ),
          h(
            "span",
            { class: "line-moves" },
            line.san.map((san, i) =>
              h(
                "button",
                {
                  class: i === 0 && `first r${rank}`,
                  "aria-pressed": String(preview?.line === line && preview.step === i),
                  onclick: () => openLine(line, i),
                },
                san,
              ),
            ),
          ),
        ),
      ),
    );
  }

  function moveList() {
    const marked = new Set(keys.map((k) => k.ply));
    const buttons = [];
    const rows = [];
    for (const move of moves) {
      const button = h(
        "button",
        { class: `move ${marked.has(move.ply) ? "key" : ""}`, onclick: () => jump(move.ply) },
        h("span", null, move.san),
        ["brilliant", "great", "tricky", ...ERRORS].includes(move.class) && badge(move.class),
      );
      buttons.push(button);
      if (move.color === "white" || !rows.length) {
        rows.push(h("li", null, h("span", { class: "number" }, `${move.number}.`)));
        if (move.color === "black") rows.at(-1).append(h("span", { class: "move" }, "…"));
      }
      rows.at(-1).append(button);
    }
    const element = h("ol", { class: "moves" }, rows);
    let marker = null;
    return {
      element,
      mark(at) {
        marker?.removeAttribute("aria-current");
        marker = buttons[at - 1];
        if (!marker) return void (element.scrollTop = 0);
        marker.setAttribute("aria-current", "true");
        // Scroll only the list, never the page.
        const row = marker.parentElement;
        const top = row.offsetTop - element.offsetTop;
        const bottom = top + row.offsetHeight;
        if (top < element.scrollTop || bottom > element.scrollTop + element.clientHeight)
          element.scrollTop = top - element.clientHeight / 2;
      },
    };
  }

  function graphView() {
    const width = Math.max(1, moves.length);
    const points = positions.map((p, i) => `${i},${100 - p.white_win}`);
    const cursor = svg("line", { class: "cursor", y1: 0, y2: 100 });
    const chart = svg(
      "svg",
      { viewBox: `0 0 ${width} 100`, preserveAspectRatio: "none" },
      svg("polygon", { class: "area", points: `0,100 ${points.join(" ")} ${width},100` }),
      svg("line", { class: "half", x1: 0, x2: width, y1: 50, y2: 50 }),
      cursor,
    );
    const dots = keys
      .filter((k) => k.ply)
      .map((k) =>
        h("span", {
          class: `dot k-${moves[k.ply - 1].class}`,
          title: k.title,
          style: `left:${(100 * k.ply) / width}%;top:${100 - positions[k.ply].white_win}%`,
        }),
      );
    const element = h(
      "div",
      {
        class: "graph",
        role: "img",
        "aria-label": "White's winning chances through the game",
        onclick: (event) => {
          const box = element.getBoundingClientRect();
          jump(Math.round(((event.clientX - box.left) / box.width) * width));
        },
      },
      chart,
      dots,
    );
    return {
      element,
      mark(at) {
        cursor.setAttribute("x1", at);
        cursor.setAttribute("x2", at);
      },
    };
  }

  function playerCard(color, isUser) {
    const side = data.players[color];
    const { elo } = side;
    const shown = Object.keys(CLASSES).filter(
      (c) => side.counts[c] && !["book", "forced", "good", "excellent"].includes(c),
    );
    return h(
      "div",
      { class: "player" },
      h(
        "div",
        { class: "name" },
        h("span", { class: `side ${color}` }),
        side.name,
        isUser && h("small", null, "you"),
      ),
      h(
        "dl",
        null,
        h("div", { title: "How well the whole game was played." }, h("dt", null, "Game rating"), h("dd", null, side.game_rating ?? "–", h("small", null, "/10"))),
        h("div", null, h("dt", null, "Accuracy"), h("dd", null, side.accuracy ?? "–")),
        h(
          "div",
          { title: "Estimated from this one game, so the range is wide." },
          h("dt", null, "Played like"),
          h("dd", null, elo ? elo.rating : "–"),
          h("small", null, elo ? `likely ${elo.low} to ${elo.high}` : "too short to say"),
        ),
      ),
      h(
        "div",
        { class: "counts" },
        shown.map((c) => h("span", { title: CLASSES[c][1] }, badge(c), side.counts[c])),
      ),
    );
  }

  function onKey(event) {
    if (event.target.closest?.("input, textarea, select") || event.metaKey || event.ctrlKey) return;
    const actions = {
      ArrowRight: () => step(1),
      ArrowLeft: () => step(-1),
      Home: () => jump(0),
      End: () => jump(moves.length),
      Escape: () => (preview || retry || branch.length) && go(ply),
    };
    if (!actions[event.key]) return;
    event.preventDefault();
    actions[event.key]();
  }
  addEventListener("keydown", onKey);

  evalBar.classList.toggle("flipped", board.flipped);
  const other = game.color === "white" ? "black" : "white";
  players.append(playerCard(game.color, true), playerCard(other, false));
  const element = h(
    "div",
    { class: "review" },
    h(
      "div",
      { class: "board-side" },
      h("div", { class: "board-wrap" }, evalBar, board.element),
      controls,
      graph.element,
    ),
    h(
      "div",
      { class: "panel" },
      players,
      coach,
      h("div", { class: "key-nav" }, previousKey, nextKey),
      lines,
      list.element,
    ),
  );
  draw();
  if (startWithRetry && ply > 0) startRetry();
  return {
    element,
    stop: () => {
      stopPlaying();
      removeEventListener("keydown", onKey);
    },
  };
}
