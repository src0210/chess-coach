import { Board } from "./board.js";
import { api, badge, CLASSES, h, svg } from "./dom.js";

const ERRORS = ["inaccuracy", "mistake", "miss", "blunder"];

export async function reviewView(id, startPly) {
  const game = await api(`games/${id}`);
  if (game.status === "done") return review(game, Number(startPly) || 0);
  return waiting(game);
}

function waiting(game) {
  const bar = h("progress", { value: game.progress, max: 1, "aria-label": "Review progress" });
  const text = h("p", { class: "quiet" }, "Working through every position with Stockfish.");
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
      bar,
      text,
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

function review(game, startPly) {
  const { review: data } = game;
  const { moves, positions, key_moments: keys } = data;
  const board = new Board();
  board.flipped = game.color === "black";

  let ply = Math.min(startPly, moves.length);
  let showBest = localStorage.getItem("coach.best") !== "off";
  let preview = null; // {from: ply, line, step} while looking at an engine line
  let retry = null; // {ply, result, busy} while the user looks for a better move
  let playing = null;

  const evalFill = h("div", { class: "eval-fill" });
  const evalText = h("span", { class: "eval-text" });
  const evalBar = h("div", { class: "eval-bar", role: "img" }, evalFill, evalText);
  const coach = h("section", { class: "coach", "aria-live": "polite" });
  const lines = h("section", { class: "lines" });
  const players = h("div", { class: "players" }); // only on the summary, to keep moves in view
  const list = moveList();
  const graph = graphView();

  const controls = h(
    "div",
    { class: "controls" },
    h("button", { onclick: () => go(0), "aria-label": "First position", title: "Start" }, "⏮"),
    h("button", { onclick: () => step(-1), "aria-label": "Previous move", title: "Left arrow" }, "◀"),
    h("button", { onclick: togglePlay, "aria-label": "Play through the game", class: "play" }, "Play"),
    h("button", { onclick: () => step(1), "aria-label": "Next move", title: "Right arrow" }, "▶"),
    h("button", { onclick: () => go(moves.length), "aria-label": "Last position", title: "End" }, "⏭"),
    h("button", { onclick: flip, "aria-label": "Flip the board", title: "Flip" }, "⇅"),
  );
  const nextKey = h("button", { class: "primary", onclick: goNextKey }, "Next key moment");
  const bestToggle = h("input", {
    type: "checkbox",
    checked: showBest,
    onchange: () => {
      showBest = bestToggle.checked;
      localStorage.setItem("coach.best", showBest ? "on" : "off");
      draw();
    },
  });

  function flip() {
    board.flip();
    evalBar.classList.toggle("flipped", board.flipped);
  }

  function go(target) {
    ply = Math.max(0, Math.min(moves.length, target));
    preview = retry = null;
    history.replaceState(null, "", `#/game/${game.id}/${ply}`);
    draw();
  }

  function step(by) {
    stopPlaying();
    if (preview) {
      preview.step = Math.max(0, Math.min(preview.line.fens.length - 1, preview.step + by));
      draw();
    } else go(ply + by);
  }

  function goNextKey() {
    stopPlaying();
    go(keys.find((k) => k > ply) ?? keys[0]);
  }

  function togglePlay() {
    if (playing) return stopPlaying();
    if (ply === moves.length) go(0);
    controls.querySelector(".play").textContent = "Pause";
    playing = setInterval(() => {
      if (ply >= moves.length) stopPlaying();
      else go(ply + 1);
    }, 1200);
  }

  function stopPlaying() {
    clearInterval(playing);
    playing = null;
    controls.querySelector(".play").textContent = "Play";
  }

  function startRetry() {
    stopPlaying();
    preview = null;
    retry = { ply, result: null, busy: false };
    draw();
  }

  async function tryMove(uci) {
    const attempt = retry;
    attempt.busy = true;
    draw();
    try {
      attempt.result = await api("try", { fen: positions[attempt.ply - 1].fen, move: uci });
      attempt.result.uci = uci;
    } catch (error) {
      attempt.result = { error: error.message };
    }
    attempt.busy = false;
    if (retry === attempt) draw();
  }

  function draw() {
    const move = moves[ply - 1];
    board.onMove = null;
    if (retry) {
      const done = retry.result && !retry.result.error;
      if (!done && !retry.busy) board.onMove = tryMove;
      board.show(
        done
          ? { fen: retry.result.fen, last: retry.result.uci }
          : { fen: positions[retry.ply - 1].fen, last: moves[retry.ply - 2]?.uci },
      );
    } else if (preview) {
      const { line, step: at } = preview;
      board.show({ fen: line.fens[at], last: line.moves[at] });
    } else {
      const here = positions[ply];
      board.show({
        fen: here.fen,
        last: move?.uci,
        mark: move && { square: move.uci.slice(2, 4), kind: move.class },
        arrows: showBest ? here.lines.map((l, rank) => ({ uci: l.moves[0], rank })) : [],
      });
    }
    board.element.classList.toggle("entering", Boolean(board.onMove));
    const shown = preview ? preview.line : positions[retry ? retry.ply - 1 : ply];
    evalFill.style.height = `${shown.white_win}%`;
    evalText.textContent = scoreText(shown);
    evalText.className = `eval-text ${shown.white_win >= 50 ? "for-white" : "for-black"}`;
    evalBar.setAttribute("aria-label", `White's winning chances ${Math.round(shown.white_win)}%`);
    drawCoach(move);
    drawLines();
    list.mark(ply);
    graph.mark(ply);
    players.hidden = ply > 0;
    nextKey.hidden = !keys.length;
    nextKey.textContent = keys.some((k) => k > ply) ? "Next key moment" : "Back to first key moment";
  }

  function drawCoach(move) {
    if (retry) return drawRetry();
    if (!move) {
      const count = keys.length;
      const intro = count
        ? `${count} ${count === 1 ? "moment stands" : "moments stand"} out in this game. ` +
          "Step through every move, or jump straight to them."
        : "No big swings in this game. Step through to see each move.";
      coach.replaceChildren(
        h("h2", null, data.opening ? data.opening.name : "Starting position"),
        h("p", null, intro),
      );
      return;
    }
    const dots = move.color === "white" ? "." : "...";
    const isError = ERRORS.includes(move.class);
    const better = positions[ply - 1].lines[0];
    coach.replaceChildren(
      h(
        "h2",
        null,
        badge(move.class),
        `${move.number}${dots}${move.san}`,
        h("span", { class: `kind t-${move.class}` }, CLASSES[move.class][1]),
        h("span", { class: "rating", title: "Move rating" }, h("b", null, move.rating), "/10"),
      ),
      h("p", null, move.comment),
      h(
        "div",
        { class: "row" },
        isError && h("button", { onclick: startRetry }, "Find a better move"),
        isError &&
          better &&
          h("button", { onclick: () => open(ply - 1, better, 0) }, `Show ${better.san[0]}`),
      ),
    );
  }

  function drawRetry() {
    const { result, busy } = retry;
    const side = moves[retry.ply - 1].color === "white" ? "White" : "Black";
    const played = moves[retry.ply - 1].san;
    const giveUp = h("button", { onclick: () => go(retry.ply) }, "Back to the game");
    if (!result || result.error) {
      coach.replaceChildren(
        h("h2", null, `Find something better than ${played}`),
        h(
          "p",
          null,
          busy
            ? "Checking your move."
            : result?.error || `${side} to move. Pick a piece, then the square it goes to.`,
        ),
        h("div", { class: "row" }, giveUp),
      );
      return;
    }
    const verdict = result.is_best
      ? `${result.san} is the best move.`
      : result.good
        ? `${result.san} works well.`
        : `${result.san} isn't it.`;
    const detail = result.good
      ? "It keeps the winning chances you had."
      : result.why_not
        ? `${result.why_not}.`
        : `It still gives up ${Math.round(result.loss)} points of winning chances.`;
    coach.replaceChildren(
      h(
        "h2",
        null,
        verdict,
        h("span", { class: "rating" }, h("b", null, result.rating), "/10"),
      ),
      h("p", null, detail),
      h("div", { class: "row" }, !result.good && h("button", { onclick: startAgain }, "Try again"), giveUp),
    );
  }

  function startAgain() {
    retry = { ply: retry.ply, result: null, busy: false };
    draw();
  }

  function open(from, line, at) {
    stopPlaying();
    retry = null;
    preview = { from, line, step: at };
    draw();
  }

  function drawLines() {
    if (retry) return lines.replaceChildren();
    const from = preview ? preview.from : ply;
    const here = positions[from];
    const turn = here.fen.split(" ")[1] === "w" ? "White" : "Black";
    lines.replaceChildren(
      h(
        "div",
        { class: "lines-head" },
        h("h3", null, here.lines.length ? `Best moves for ${turn}` : "The game is over"),
        preview
          ? h("button", { onclick: () => go(ply) }, "Back to the game")
          : h("label", { class: "check" }, bestToggle, "Show"),
      ),
      ...(showBest || preview ? here.lines : []).map((line, rank) =>
        h(
          "div",
          { class: "line" },
          h("span", { class: `line-score ${line.white_win >= 50 ? "for-white" : "for-black"}` }, scoreText(line)),
          h(
            "span",
            { class: "line-moves" },
            line.san.map((san, i) =>
              h(
                "button",
                {
                  class: `${i === 0 ? `first r${rank}` : ""}`,
                  "aria-pressed": String(preview?.line === line && preview.step === i),
                  onclick: () => open(from, line, i),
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
    const buttons = [];
    const rows = [];
    for (const move of moves) {
      const button = h(
        "button",
        { class: "move", onclick: () => (stopPlaying(), go(move.ply)) },
        h("span", null, move.san),
        keys.includes(move.ply) || ERRORS.includes(move.class) ? badge(move.class) : null,
      );
      buttons.push(button);
      if (move.color === "white" || !rows.length) {
        rows.push(h("li", null, h("span", { class: "number" }, `${move.number}.`)));
        if (move.color === "black") rows.at(-1).append(h("span", { class: "move" }, "…"));
      }
      rows.at(-1).append(button);
    }
    const element = h("ol", { class: "moves" }, rows);
    let current = null;
    return {
      element,
      mark(at) {
        current?.removeAttribute("aria-current");
        current = buttons[at - 1];
        if (!current) return void (element.scrollTop = 0);
        current.setAttribute("aria-current", "true");
        // Scroll only the list, never the page.
        const row = current.parentElement;
        const top = row.offsetTop - element.offsetTop;
        if (top < element.scrollTop || top + row.offsetHeight > element.scrollTop + element.clientHeight)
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
    const dots = keys.map((k) =>
      h("span", {
        class: `dot k-${moves[k - 1].class}`,
        style: `left:${(100 * k) / width}%;top:${100 - positions[k].white_win}%`,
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
          stopPlaying();
          go(Math.round(((event.clientX - box.left) / box.width) * width));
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

  function onKey(event) {
    if (event.target.closest("input, textarea, select") || event.metaKey || event.ctrlKey) return;
    const actions = {
      ArrowRight: () => step(1),
      ArrowLeft: () => step(-1),
      Home: () => (stopPlaying(), go(0)),
      End: () => (stopPlaying(), go(moves.length)),
      Escape: () => (preview || retry) && go(ply),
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
      nextKey,
      lines,
      list.element,
    ),
  );

  function playerCard(color, isUser) {
    const side = data.players[color];
    const { elo } = side;
    const shown = Object.keys(CLASSES).filter(
      (c) => side.counts[c] && !["book", "forced", "good", "excellent"].includes(c),
    );
    return h(
      "div",
      { class: "player" },
      h("div", { class: "name" }, h("span", { class: `side ${color}` }), side.name, isUser && h("small", null, "you")),
      h(
        "dl",
        null,
        h("div", null, h("dt", null, "Accuracy"), h("dd", null, side.accuracy ?? "–")),
        h("div", null, h("dt", null, "Average move"), h("dd", null, side.move_rating ?? "–", h("small", null, "/10"))),
        h(
          "div",
          { title: "Estimated from this one game, so the range is wide. Lichess scale." },
          h("dt", null, "Played like"),
          h("dd", null, elo ? elo.rating : "–"),
          h("small", null, elo ? `likely ${elo.low} to ${elo.high}` : "too short to say"),
        ),
      ),
      h("div", { class: "counts" }, shown.map((c) => h("span", { title: CLASSES[c][1] }, badge(c), side.counts[c]))),
    );
  }

  draw();
  return {
    element,
    stop: () => {
      stopPlaying();
      removeEventListener("keydown", onKey);
    },
  };
}
