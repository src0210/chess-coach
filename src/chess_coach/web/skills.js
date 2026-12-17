import { Board, playUci } from "./board.js";
import { api, h, me, plural, wait } from "./dom.js";
import { Chess } from "./vendor/chess.js";

const enc = encodeURIComponent;

// key, name, the rating it starts at, what it covers
const LEVELS = [
  ["beginner", "Beginner", 0, "Keeping your pieces safe and seeing simple threats"],
  ["intermediate", "Intermediate", 900, "Tactics that win material, and finishing the game"],
  ["advanced", "Advanced", 1500, "Deeper calculation and long-term plans"],
];

export async function skillsView() {
  const [{ skills }, player, profile] = await Promise.all([
    api(`skills?player=${enc(me())}`),
    api(`player?name=${enc(me())}`),
    api(`profile?player=${enc(me())}`).catch((error) => {
      if (error.status === 404) return null; // nothing reviewed yet
      throw error;
    }),
  ]);
  const focus = new Map((profile?.weaknesses || []).slice(0, 4).map((t) => [t.key, t]));
  const strong = new Set((profile?.strengths || []).map((t) => t.key));
  const level = LEVELS.findLast(([, , from]) => player.rating >= from)[0];
  const card = (skill, note) =>
    h(
      "a",
      { class: "skill-card", href: `#/skills/${skill.key}` },
      h("b", null, skill.name),
      h("span", null, skill.advice),
      h("small", null, [note, skill.solved && `${plural(skill.solved, "puzzle")} solved`].filter(Boolean).join(", ")),
    );
  const byKey = new Map(skills.map((s) => [s.key, s]));
  return {
    element: h(
      "div",
      { class: "page skills" },
      h("h1", null, "Skills"),
      focus.size
        ? h(
            "section",
            null,
            h("h2", null, "Work on these first"),
            h("div", { class: "skill-grid focus" }, [...focus.keys()].map((k) => card(byKey.get(k)))),
          )
        : h("p", { class: "quiet" }, "Play a few games and the coach will tell you where to start. Until then, your own level is a good place to begin."),
      LEVELS.map(([key, name, , about]) => {
        const own = key === level;
        const rows = skills.filter((s) => s.level === key);
        const done = rows.filter((s) => strong.has(s.key)).length;
        return h(
          "details",
          { class: "tier", open: own },
          h(
            "summary",
            null,
            h("b", null, name),
            h("span", null, about),
            h("small", null, own ? "Your level" : done ? `${plural(done, "strength")}` : plural(rows.length, "skill")),
          ),
          h(
            "div",
            { class: "skill-grid" },
            rows.map((s) => card(s, focus.has(s.key) ? "Recommended for you" : strong.has(s.key) && "One of your strengths")),
          ),
        );
      }),
    ),
  };
}

export async function skillView(key) {
  const skill = await api(`skills/${key}?player=${enc(me())}`);
  const { record } = skill;
  const facts = record && [
    record.found && `spotted it ${plural(record.found, "time")}`,
    record.missed && `missed it ${plural(record.missed, "time")}`,
    record.allowed && `been caught out ${plural(record.allowed, "time")}`,
  ].filter(Boolean);
  const trainer = puzzles(skill);
  return {
    element: h(
      "div",
      { class: "page skill" },
      h("p", null, h("a", { href: "#/skills" }, "All skills")),
      h("h1", null, skill.name),
      h("p", { class: "lead" }, skill.advice),
      facts?.length > 0 &&
        h("p", { class: "quiet" }, `In your games you have ${new Intl.ListFormat("en").format(facts)}.`),
      h("section", null, h("h2", null, "Practise"), trainer.element),
      record?.examples.length > 0 &&
        h(
          "section",
          null,
          h("h2", null, "From your own games"),
          h("p", { class: "quiet" }, "Pick one and find the move you missed."),
          h("div", { class: "examples" }, record.examples.map(example)),
        ),
    ),
    stop: trainer.stop,
  };
}

function example(e) {
  const board = new Board();
  if (e.color === "black") board.flip();
  board.show({ fen: e.fen });
  return h(
    "a",
    { class: "example", href: `#/game/${e.game}/${e.ply}/retry` },
    board.element,
    h("b", null, `You played ${e.move}`),
    h("small", null, `Against ${e.opponent}`),
  );
}

// A run of puzzles on one theme, matched to the player's rating.
function puzzles(skill) {
  const queue = [...skill.puzzles];
  let solved = skill.solved;
  let puzzle = null;
  let at = 0; // next move in the solution
  let fen = null;
  let failed = false;
  let visit = 0;
  const board = new Board({ onMove });
  const title = h("h3");
  const text = h("p", { role: "status" });
  const count = h("p", { class: "quiet" });
  const buttons = h("div", { class: "row" });

  function report(ok) {
    api(`puzzles/${puzzle.id}`, { player: me(), theme: skill.key, solved: ok }).catch(() => {});
  }

  function advance(uci, play) {
    fen = playUci(fen, uci).fen;
    board.show({ fen, last: uci, play });
  }

  async function next() {
    const mine = ++visit;
    if (!queue.length) {
      const more = await api(`skills/${skill.key}?player=${enc(me())}`);
      queue.push(...more.puzzles.filter((p) => p.id !== puzzle?.id));
      if (mine !== visit) return;
    }
    puzzle = queue.shift();
    if (!puzzle) {
      title.textContent = "You've solved them all";
      text.textContent = "Try another skill.";
      return buttons.replaceChildren();
    }
    await begin();
  }

  async function begin() {
    const mine = ++visit;
    at = 1;
    failed = false;
    fen = puzzle.fen;
    const black = fen.split(" ")[1] === "w"; // the opponent moves first
    if (board.flipped !== black) board.flip();
    board.show({ fen });
    title.textContent = `${black ? "Black" : "White"} to play`;
    text.textContent = "Find the best move.";
    count.textContent = `Puzzle rating ${puzzle.rating}. ${solved} solved on this skill.`;
    buttons.replaceChildren(h("button", { onclick: reveal }, "Show the answer"));
    await wait(600);
    if (mine === visit) advance(puzzle.moves[0], true);
  }

  async function onMove(uci) {
    const mine = visit;
    const before = fen;
    const mates = new Chess(playUci(fen, uci).fen).isCheckmate();
    if (uci !== puzzle.moves[at] && !mates) {
      if (!failed) report(false);
      failed = true;
      advance(uci, false);
      title.textContent = "Not that one";
      text.textContent = "Have another look.";
      await wait(900);
      if (mine !== visit) return;
      fen = before;
      return board.show({ fen, last: puzzle.moves[at - 1], play: true });
    }
    advance(uci, false);
    at += 1;
    if (mates || at >= puzzle.moves.length) return finish();
    title.textContent = "Yes";
    text.textContent = "Keep going.";
    await wait(600);
    if (mine === visit) advance(puzzle.moves[at++], true);
  }

  function finish() {
    if (!failed) {
      report(true);
      solved += 1;
    }
    title.textContent = failed ? "Solved in the end" : "Solved";
    text.textContent = failed ? "It will come round again." : "Nicely done.";
    count.textContent = `${solved} solved on this skill.`;
    buttons.replaceChildren(h("button", { class: "primary", onclick: next }, "Next puzzle"));
  }

  async function reveal() {
    const mine = ++visit;
    if (!failed) report(false);
    failed = true;
    title.textContent = "The answer";
    text.textContent = "Watch how it works.";
    buttons.replaceChildren();
    if (fen === puzzle.fen) advance(puzzle.moves[0], false);
    while (at < puzzle.moves.length) {
      await wait(900);
      if (mine !== visit) return;
      advance(puzzle.moves[at++], false);
    }
    buttons.replaceChildren(
      h("button", { onclick: begin }, "Try it yourself"),
      h("button", { class: "primary", onclick: next }, "Next puzzle"),
    );
  }

  next().catch((error) => (text.textContent = error.message));
  return {
    element: h("div", { class: "trainer" }, board.element, h("div", null, title, text, buttons, count)),
    stop: () => (visit += 1),
  };
}
