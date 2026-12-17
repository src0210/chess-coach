import { api, h, me, svg } from "./dom.js";

const enc = encodeURIComponent;

export async function profileView() {
  const [player, p] = await Promise.all([
    api(`player?name=${enc(me())}`),
    api(`profile?player=${enc(me())}`).catch((error) => {
      if (error.status === 404) return null;
      throw error;
    }),
  ]);
  const rated = player.history.length - 1;
  return {
    element: h(
      "div",
      { class: "page profile" },
      h("h1", null, player.name),
      h(
        "dl",
        { class: "headline" },
        stat(
          "Rating",
          player.rating,
          rated
            ? `${player.provisional ? "settling, " : ""}give or take ${player.range}`
            : "your starting level",
        ),
        p &&
          stat(
            "Moves play like",
            p.elo?.rating ?? "–",
            p.elo ? `likely ${p.elo.low} to ${p.elo.high}` : "needs a longer game",
          ),
        p && stat("Average move", p.move_rating ?? "–", "out of 10"),
        p && stat("Accuracy", p.accuracy ?? "–", trendText(p.trend.change)),
        p && stat("Record", `${p.results.won}–${p.results.drawn}–${p.results.lost}`, "won, drawn, lost"),
      ),
      h(
        "details",
        { class: "explain" },
        h("summary", null, "How these are worked out"),
        h("p", null, "Your rating comes from results: beat a stronger bot and it rises, lose to a weaker one and it falls. It moves a lot in your first games, then settles."),
        h("p", null, "“Moves play like” ignores results and looks only at the quality of your moves, compared with thousands of people's games. It starts from your own level and the range narrows as you play more."),
        h("p", null, "All ratings here are on the Chess.com rapid scale. Lichess numbers run about 300 to 500 points higher for most players."),
      ),
      !p && h("p", null, "Play a game and your strengths and openings will show up here. ", h("a", { href: "#/play" }, "Choose an opponent")),
      rated > 1 && h("section", null, h("h2", null, "Rating"), chart(player.history.map((value) => ({ value })), 50)),
      p && details(p),
    ),
  };
}

function details(p) {
  const worst = Math.max(...p.weaknesses.map((t) => t.cost_per_game), 1);
  return [
    h(
      "div",
      { class: "columns" },
      h(
        "section",
        null,
        h("h2", null, "Skills to work on"),
        p.weaknesses.length
          ? p.weaknesses.slice(0, 4).map((t) =>
              h(
                "a",
                { class: "focus-skill", href: `#/skills/${t.key}` },
                h("b", null, t.name),
                h("span", { class: "bar", title: "How much this costs you" }, h("i", { style: `width:${(100 * t.cost_per_game) / worst}%` })),
                h("span", null, t.advice),
              ),
            )
          : h("p", { class: "quiet" }, "No repeated pattern yet. A skill shows up once it has cost you three times."),
      ),
      h(
        "div",
        null,
        h("h2", null, "Strengths"),
        p.strengths.length
          ? h("ul", { class: "plain" }, p.strengths.map((t) => h("li", null, h("a", { href: `#/skills/${t.key}` }, t.name))))
          : h("p", { class: "quiet" }, "Nothing proven yet."),
        h("h2", null, "By phase"),
        Object.entries(p.phases).map(([name, row]) =>
          h(
            "div",
            { class: "phase" },
            h("span", null, name[0].toUpperCase() + name.slice(1)),
            h("span", { class: "bar good" }, h("i", { style: `width:${row.accuracy}%` })),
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
    p.trend.points.length > 1 &&
      h(
        "section",
        null,
        h("h2", null, "Accuracy by game"),
        chart(
          p.trend.points
            .filter((t) => t.accuracy !== null)
            .map((t) => ({ value: t.accuracy, href: `#/game/${t.game}`, date: t.date })),
          5,
          100,
        ),
      ),
    p.openings.length > 0 && h("section", null, h("h2", null, "Openings"), openings(p.openings)),
  ];
}

const stat = (label, value, note) =>
  h("div", null, h("dt", null, label), h("dd", null, value), note && h("small", null, note));

const trendText = (change) => {
  if (change === null) return "average per game";
  if (Math.abs(change) < 1) return "steady";
  return `${change > 0 ? "up" : "down"} ${Math.abs(change)} in recent games`;
};

function chart(rows, margin, cap = Infinity) {
  const values = rows.map((r) => r.value);
  const low = Math.max(0, Math.floor(Math.min(...values) - margin));
  const high = Math.min(cap, Math.ceil(Math.max(...values) + margin));
  const x = (i) => (rows.length > 1 ? (100 * i) / (rows.length - 1) : 50);
  const y = (v) => 100 - (100 * (v - low)) / (high - low);
  return h(
    "div",
    { class: "trend" },
    h("span", { class: "axis top-label" }, high),
    h("span", { class: "axis bottom-label" }, low),
    h(
      "div",
      { class: "plot" },
      svg(
        "svg",
        { viewBox: "0 0 100 100", preserveAspectRatio: "none", "aria-hidden": "true" },
        svg("polyline", { points: rows.map((r, i) => `${x(i)},${y(r.value)}`).join(" ") }),
      ),
      rows.map((r, i) =>
        h(r.href ? "a" : "span", {
          class: "point",
          href: r.href,
          style: `left:${x(i)}%;top:${y(r.value)}%`,
          title: `${r.value}${r.date ? ` on ${r.date}` : ""}`,
          "aria-label": r.href && `Game ${i + 1}: ${r.value}`,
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
