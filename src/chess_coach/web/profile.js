import { api, h, svg } from "./dom.js";
import { playerName, setPlayer } from "./games.js";

export async function profileView() {
  const { players } = await api("players");
  if (!players.length) {
    return {
      element: h(
        "div",
        { class: "page" },
        h("h1", null, "Profile"),
        h("p", null, "Review a few games first. ", h("a", { href: "#/" }, "Add a game")),
      ),
    };
  }
  const saved = players.find((p) => p.name === playerName()) || players[0];
  const body = h("div");
  const picker = h(
    "select",
    { "aria-label": "Player", onchange: () => show(picker.value) },
    players.map((p) =>
      h("option", { value: p.name, selected: p === saved }, `${p.name} (${p.games})`),
    ),
  );

  async function show(name) {
    setPlayer(name);
    try {
      const profile = await api(`profile?player=${encodeURIComponent(name)}`);
      if (picker.value === name) body.replaceChildren(...render(profile));
    } catch (error) {
      body.replaceChildren(h("p", { class: "quiet" }, error.message));
    }
  }
  await show(saved.name);
  return {
    element: h(
      "div",
      { class: "page profile" },
      h("div", { class: "profile-head" }, h("h1", null, "Profile"), players.length > 1 && picker),
      body,
    ),
  };
}

function render(p) {
  const { won, drawn, lost } = p.results;
  return [
    p.games < 5 &&
      h(
        "p",
        { class: "note" },
        `Based on ${p.games} ${p.games === 1 ? "game" : "games"}. Patterns get reliable from about ten.`,
      ),
    h(
      "dl",
      { class: "headline" },
      stat("Playing strength", p.elo?.rating ?? "–", p.elo ? `likely ${p.elo.low} to ${p.elo.high}, Lichess scale` : "needs a longer game"),
      stat("Accuracy", p.accuracy ?? "–", trendText(p.trend.change)),
      stat("Average move", p.move_rating ?? "–", "out of 10"),
      stat("Record", `${won}–${drawn}–${lost}`, "won, drawn, lost"),
    ),
    h(
      "div",
      { class: "columns" },
      h(
        "section",
        { class: "wide" },
        h("h2", null, "Work on these"),
        h("p", { class: "quiet" }, "Ranked by how many percentage points of winning chances each one costs you in an average game."),
        p.weaknesses.length
          ? p.weaknesses.slice(0, 5).map(weakness)
          : h("p", { class: "quiet" }, "No repeated pattern yet. A theme shows up here once it has cost you three times."),
      ),
      h(
        "div",
        null,
        h("h2", null, "Strengths"),
        p.strengths.length
          ? h("ul", { class: "plain" }, p.strengths.map((t) => h("li", null, h("b", null, t.name), ` found ${t.found} of ${t.found + t.missed}`)))
          : h("p", { class: "quiet" }, "Nothing proven yet."),
        h("h2", null, "By phase"),
        Object.entries(p.phases).map(([name, row]) =>
          h(
            "div",
            { class: "phase" },
            h("span", null, name[0].toUpperCase() + name.slice(1)),
            h("meter", { min: 0, max: 100, value: row.accuracy, "aria-label": `${name} accuracy` }),
            h("b", null, row.accuracy),
          ),
        ),
        h("h2", null, "Finishing"),
        h(
          "ul",
          { class: "plain" },
          h("li", null, `Won ${p.conversion.converted} of ${p.conversion.winning} games where you were clearly winning`),
          h("li", null, `Saved ${p.conversion.saved} of ${p.conversion.losing} games where you were clearly losing`),
        ),
      ),
    ),
    p.trend.points.length > 1 && h("section", null, h("h2", null, "Accuracy by game"), trend(p.trend.points)),
    p.openings.length > 0 && h("section", null, h("h2", null, "Openings"), openings(p.openings)),
  ].filter(Boolean);
}

const stat = (label, value, note) =>
  h("div", null, h("dt", null, label), h("dd", null, value), note && h("small", null, note));

const trendText = (change) => {
  if (change === null) return "average per game";
  if (Math.abs(change) < 1) return "steady";
  return `${change > 0 ? "up" : "down"} ${Math.abs(change)} in recent games`;
};

function weakness(t) {
  const facts = [
    t.missed && `missed ${t.missed} ${t.missed === 1 ? "time" : "times"}`,
    t.allowed && `went against you ${t.allowed} ${t.allowed === 1 ? "time" : "times"}`,
    t.found && `found ${t.found}`,
  ].filter(Boolean);
  const line = facts.join(", ");
  return h(
    "article",
    { class: "weakness" },
    h("h3", null, t.name, h("span", { title: "Winning chances lost" }, `−${Math.round(t.cost_per_game)} points a game`)),
    h("p", { class: "quiet" }, `${line[0].toUpperCase()}${line.slice(1)}.`),
    h("p", null, t.advice),
    h(
      "p",
      { class: "examples" },
      t.examples.map((e) =>
        h("a", { href: `#/game/${e.game}/${e.ply}`, title: `Against ${e.opponent}` }, e.move),
      ),
    ),
  );
}

function trend(points) {
  const rows = points.filter((p) => p.accuracy !== null);
  const low = Math.max(0, Math.min(...rows.map((r) => r.accuracy)) - 5);
  const x = (i) => (rows.length > 1 ? (100 * i) / (rows.length - 1) : 50);
  const y = (v) => 100 - (100 * (v - low)) / (100 - low);
  return h(
    "div",
    { class: "trend" },
    h("span", { class: "axis top-label" }, "100"),
    h("span", { class: "axis bottom-label" }, Math.round(low)),
    h(
      "div",
      { class: "plot" },
      svg(
        "svg",
        { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("polyline", { points: rows.map((r, i) => `${x(i)},${y(r.accuracy)}`).join(" ") }),
      ),
      rows.map((r, i) =>
        h("a", {
          href: `#/game/${r.game}`,
          style: `left:${x(i)}%;top:${y(r.accuracy)}%`,
          title: `${r.accuracy}${r.date ? ` on ${r.date}` : ""}`,
          "aria-label": `Game ${i + 1}: accuracy ${r.accuracy}`,
        }),
      ),
    ),
  );
}

function openings(rows) {
  return h(
    "div",
    { class: "scroll" },
    h(
      "table",
      null,
      h("thead", null, h("tr", null, ["Opening", "Side", "Games", "Score", "Accuracy"].map((t) => h("th", null, t)))),
      h(
        "tbody",
        null,
        rows.slice(0, 12).map((r) =>
          h(
            "tr",
            null,
            h("td", null, r.name),
            h("td", null, r.color === "white" ? "White" : "Black"),
            h("td", null, r.games),
            h("td", null, r.score === null ? "–" : `${r.score}%`),
            h("td", null, r.accuracy ?? "–"),
          ),
        ),
      ),
    ),
  );
}
