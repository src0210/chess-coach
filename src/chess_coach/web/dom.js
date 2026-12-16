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

export const h = (tag, props, ...children) =>
  fill(document.createElement(tag), props, children);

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
