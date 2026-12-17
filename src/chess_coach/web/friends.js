import { Board } from "./board.js";
import { api, friendly, h, me, plural, setFriendly } from "./dom.js";
import { Chess } from "./vendor/chess.js";

// Two people sharing one screen. The game lives in this browser until it ends,
// then each player gets a copy to review. These games don't change ratings.

export async function friendsView() {
  const { players } = await api("players");
  const others = players.filter((p) => p.name !== me());
  const details = await Promise.all(
    others.slice(0, 20).map((p) => api(`player?name=${encodeURIComponent(p.name)}`)),
  );
  const game = friendly();
  const name = h("input", { id: "friend", required: true, maxlength: 100, autocomplete: "off" });
  const side = h(
    "select",
    { id: "friend-side" },
    h("option", { value: "white" }, "White"),
    h("option", { value: "black" }, "Black"),
  );
  const turning = h("input", { type: "checkbox", checked: true });
  const message = h("p", { class: "error", role: "alert" });

  function start(event) {
    event.preventDefault();
    const friend = name.value.trim();
    if (!friend) return;
    if (friend.toLowerCase() === me().toLowerCase()) {
      message.textContent = "That's your own name. Enter your friend's.";
      return;
    }
    if (game?.moves.length && !confirm(`Drop the game with ${game.friend}? It won't be saved.`)) return;
    const white = side.value === "white";
    setFriendly({
      me: me(),
      friend,
      white: white ? me() : friend,
      black: white ? friend : me(),
      turning: turning.checked,
      moves: [],
    });
    location.hash = "#/friends/board";
  }

  return {
    element: h(
      "div",
      { class: "page friends" },
      h("h1", null, "Friends"),
      game &&
        h(
          "a",
          { class: "resume", href: "#/friends/board" },
          h(
            "span",
            null,
            h("b", null, `Carry on: ${game.white} against ${game.black}`),
            h("small", null, `${plural(game.moves.length, "move")} played`),
          ),
        ),
      h(
        "form",
        { class: "card-form", onsubmit: start },
        h("h2", null, "Play on this screen"),
        h("p", { class: "quiet" }, "Take turns on one device. You each get the game to review. It isn't rated."),
        h("label", { for: "friend" }, "Your friend's name"),
        name,
        h("label", { for: "friend-side" }, "Your side"),
        side,
        h("label", { class: "check" }, turning, "Turn the board after each move"),
        message,
        h("button", { class: "primary" }, "Start"),
      ),
      h(
        "section",
        null,
        h("h2", null, "Also playing here"),
        details.length
          ? h(
              "div",
              { class: "game-list" },
              details.map((p, i) =>
                h(
                  "div",
                  { class: "game-row friend-row" },
                  h(
                    "span",
                    { class: "who" },
                    h("b", null, p.name),
                    h("small", null, plural(others[i].games, "game")),
                  ),
                  p.start_rating !== null && h("span", { class: "score" }, h("b", null, p.rating), " rating"),
                  h(
                    "button",
                    {
                      "aria-label": `Play ${p.name}`,
                      onclick: () => {
                        name.value = p.name;
                        name.scrollIntoView({ block: "center" });
                        side.focus();
                      },
                    },
                    "Play",
                  ),
                ),
              ),
            )
          : h("p", { class: "quiet" }, "Nobody else yet. Friends appear here after a game."),
      ),
    ),
  };
}

function ending(chess) {
  if (chess.isCheckmate()) return [chess.turn() === "w" ? "0-1" : "1-0", "Checkmate."];
  if (chess.isStalemate()) return ["1/2-1/2", "Stalemate."];
  if (chess.isInsufficientMaterial()) return ["1/2-1/2", "Not enough pieces left to mate."];
  if (chess.isThreefoldRepetition()) return ["1/2-1/2", "The position came up three times."];
  if (chess.isDraw()) return ["1/2-1/2", "Fifty moves without progress."];
  return null;
}

export async function friendBoardView() {
  const game = friendly();
  if (!game) return friendsView();
  const chess = new Chess();
  const board = new Board({ onMove });
  const status = h("p", { class: "status", role: "status" });
  const outcome = h("section", { class: "outcome", hidden: true });
  const list = h("ol", { class: "moves" });
  const actions = h("div", { class: "row" });
  const top = h("div", { class: "seat" });
  const bottom = h("div", { class: "seat" });
  let over = null;
  let stopped = false;

  const play = (uci) => chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
  game.moves.forEach(play);

  function onMove(uci) {
    play(uci);
    game.moves.push(uci);
    setFriendly(game);
    draw();
    const end = ending(chess);
    if (end) return finish(...end);
    if (game.turning) setTimeout(() => !stopped && !over && face(), 500);
  }

  // Turns the board towards whoever moves next.
  function face() {
    if (board.flipped !== (chess.turn() === "b")) board.flip();
    draw();
  }

  function takeBack() {
    chess.undo();
    game.moves.pop();
    setFriendly(game);
    if (game.turning) face();
    else draw();
  }

  async function finish(result, reason) {
    over = { result, reason };
    draw();
    const winner = { "1-0": game.white, "0-1": game.black }[result];
    const links = h("div", { class: "row" }, h("span", { class: "quiet" }, "Saving the game."));
    outcome.hidden = false;
    outcome.replaceChildren(
      h("h2", null, winner ? `${winner} wins` : "A draw"),
      h("p", { class: "quiet" }, reason),
      links,
    );
    await save(result, links);
  }

  async function save(result, links) {
    const now = new Date();
    const pad = (n) => String(n).padStart(2, "0");
    const record = {
      white: game.white,
      black: game.black,
      result,
      moves: game.moves,
      date: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`,
    };
    try {
      // Saving twice is harmless: the server keeps one copy per player.
      const [mine] = await Promise.all(
        [game.me, game.friend].map((player) =>
          api("games", { ...record, player, color: player === game.white ? "white" : "black" }),
        ),
      );
      setFriendly(null);
      links.replaceChildren(
        h("a", { class: "button primary", href: `#/game/${mine.games[0].id}` }, "Go through it with the coach"),
        h("a", { class: "button", href: "#/friends" }, "Play again"),
      );
    } catch (error) {
      links.replaceChildren(
        h("p", { class: "error", role: "alert" }, `The game wasn't saved. ${error.message}`),
        h("button", { onclick: () => save(result, links) }, "Try again"),
      );
    }
  }

  function leave() {
    if (game.moves.length && !confirm("Drop this game? It won't be saved.")) return;
    setFriendly(null);
    location.hash = "#/friends";
  }

  function resign() {
    const white = chess.turn() === "w";
    const loser = white ? game.white : game.black;
    if (confirm(`${loser} resigns?`)) finish(white ? "0-1" : "1-0", `${loser} resigned.`);
  }

  function agree() {
    if (confirm("Have you both agreed to a draw?")) finish("1/2-1/2", "Draw agreed.");
  }

  function draw() {
    const white = chess.turn() === "w";
    const name = (isWhite) => h("b", null, isWhite ? game.white : game.black);
    board.show({ fen: chess.fen(), last: game.moves.at(-1), play: !over });
    top.replaceChildren(name(board.flipped));
    bottom.replaceChildren(name(!board.flipped));
    status.textContent = over ? "" : `${white ? game.white : game.black} to move${chess.isCheck() ? ", in check" : ""}.`;
    const rows = [];
    chess.history().forEach((san, i) => {
      if (i % 2 === 0) rows.push(h("li", null, h("span", { class: "number" }, `${i / 2 + 1}.`)));
      rows.at(-1).append(h("span", { class: "move" }, san));
    });
    list.replaceChildren(...rows);
    list.hidden = !rows.length;
    list.scrollTop = list.scrollHeight;
    actions.replaceChildren(
      ...(over
        ? []
        : game.moves.length
          ? [
              h("button", { onclick: takeBack }, "Take back"),
              h("button", { onclick: agree }, "Agree a draw"),
              h("button", { onclick: resign }, "Resign"),
              h("button", { onclick: leave }, "Drop game"),
            ]
          : [h("button", { onclick: leave }, "Leave game")]),
      h("button", { onclick: () => (board.flip(), draw()) }, "Flip board"),
    );
  }

  if (game.turning) face();
  else {
    if (game.me === game.black) board.flip();
    draw();
  }
  // The page may have been closed after the last move but before the game was saved.
  const end = ending(chess);
  if (end) finish(...end);
  return {
    element: h(
      "div",
      { class: "review playing" },
      h("div", { class: "board-side" }, top, board.element, bottom),
      h("div", { class: "panel" }, status, outcome, list, actions),
    ),
    stop: () => {
      stopped = true;
    },
  };
}
