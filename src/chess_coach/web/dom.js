// Small helpers for building elements. Text always goes in as text, never as HTML,
// because player names come from imported files.

const SVG = "http://www.w3.org/2000/svg";

function fill(element, props, children) {
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key.startsWith("on")) element.addEventListener(key.slice(2), value);
    else element.setAttribute(key, value === true ? "" : value);
  }
  element.append(...children.flat(3).filter((c) => c !== null && c !== undefined && c !== false));
  return element;
}

export const h = (tag, props, ...children) => fill(document.createElement(tag), props, children);

export const svg = (tag, props, ...children) =>
  fill(document.createElementNS(SVG, tag), props, children);

export async function api(path, body, method) {
  const response = await fetch(`api/${path}`, {
    method: method || (body ? "POST" : "GET"),
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = typeof data.detail === "string" ? data.detail : "Something went wrong.";
    throw Object.assign(new Error(detail), { status: response.status });
  }
  return data;
}

// Symbol and label for each move class, so colour is never the only cue.
export const CLASSES = {
  brilliant: ["!!", "Brilliant"],
  great: ["!", "Great"],
  tricky: ["◆", "Tricky"],
  best: ["★", "Best"],
  excellent: ["✓", "Excellent"],
  good: ["·", "Good"],
  book: ["≡", "Book"],
  forced: ["→", "Forced"],
  inaccuracy: ["?!", "Inaccuracy"],
  mistake: ["?", "Mistake"],
  miss: ["✕", "Missed chance"],
  blunder: ["??", "Blunder"],
};

export const badge = (kind) =>
  h("span", { class: `badge k-${kind}`, title: CLASSES[kind][1] }, CLASSES[kind][0]);

export const rating = (value) =>
  value !== null && h("span", { class: "rating", title: "Move rating" }, h("b", null, value), "/10");

export const avatar = (bot) =>
  h("img", { class: "avatar", src: `bots/${bot.id}.svg`, alt: "", width: 96, height: 96 });

// The coach: a face beside whatever they have to say.
export const COACH = "Ivy";
export const coachSays = (...content) => [
  h("img", { class: "coach-face", src: "coach.svg", alt: `${COACH}, your coach`, width: 64, height: 64 }),
  h("div", { class: "bubble" }, content),
];

export const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

export const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// What this browser remembers.
const recall = (key, fallback) => localStorage.getItem(`coach.${key}`) ?? fallback;
const store = (key, value) => localStorage.setItem(`coach.${key}`, value);
export const me = () => recall("player", "");
export const setMe = (name) => store("player", name);
export const SPEEDS = { slow: ["Slow", 2000], normal: ["Normal", 1300], fast: ["Fast", 750] };
export const speed = () => recall("speed", "normal");
export const setSpeed = (value) => store("speed", value);
export const PACES = { natural: ["Takes time to think", 1], quick: ["Replies at once", 0] };
export const pace = () => recall("pace", "natural");
export const setPace = (value) => store("pace", value);
export const showBest = () => recall("best", "on") === "on";
export const setShowBest = (value) => store("best", value ? "on" : "off");
// A game between two people sharing this screen, until it is finished and saved.
export const friendly = () => JSON.parse(recall("friendly", "null"));
export const setFriendly = (game) => store("friendly", JSON.stringify(game));
