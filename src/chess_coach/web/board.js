import { CLASSES, h, svg } from "./dom.js";
import { Chess } from "./vendor/chess.js";

const FILES = "abcdefgh";
const NAMES = { P: "pawn", N: "knight", B: "bishop", R: "rook", Q: "queen", K: "king" };

export function piecesOf(fen) {
  const pieces = {};
  fen
    .split(" ")[0]
    .split("/")
    .forEach((row, r) => {
      let file = 0;
      for (const c of row) {
        if (/\d/.test(c)) file += Number(c);
        else pieces[FILES[file++] + (8 - r)] = (c < "a" ? "w" : "b") + c.toUpperCase();
      }
    });
  return pieces;
}

// Plays a UCI move on a FEN. Returns {fen, san, uci} or null if it isn't legal.
export function playUci(fen, uci) {
  const chess = new Chess(fen);
  try {
    const move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    return { fen: chess.fen(), san: move.san, uci };
  } catch {
    return null;
  }
}

// Where a piece could go once the opponent has moved. Nothing is certain yet, so this
// allows captures on empty squares (pawns) and on your own pieces (taking back).
export function premoves(fen, square) {
  const pieces = piecesOf(fen);
  const piece = pieces[square];
  if (!piece) return [];
  const [color, kind] = piece;
  const file = FILES.indexOf(square[0]);
  const rank = Number(square[1]);
  const found = [];
  const add = (f, r, test = () => true) => {
    const to = FILES[f] + r;
    if (f < 0 || f > 7 || r < 1 || r > 8 || !test(to)) return false;
    found.push(to);
    return !pieces[to];
  };
  const slide = (steps) =>
    steps.forEach(([df, dr]) => {
      for (let n = 1; add(file + df * n, rank + dr * n); n++);
    });
  const straight = [[1, 0], [-1, 0], [0, 1], [0, -1]];
  const diagonal = [[1, 1], [1, -1], [-1, 1], [-1, -1]];
  if (kind === "P") {
    const up = color === "w" ? 1 : -1;
    const empty = (to) => !pieces[to];
    if (add(file, rank + up, empty) && rank === (color === "w" ? 2 : 7)) add(file, rank + 2 * up, empty);
    add(file - 1, rank + up);
    add(file + 1, rank + up);
  } else if (kind === "N") {
    for (const [a, b] of [[1, 2], [2, 1]])
      for (const [x, y] of diagonal) add(file + a * x, rank + b * y);
  } else if (kind === "K") {
    for (const [x, y] of [...straight, ...diagonal]) add(file + x, rank + y);
    const rights = fen.split(" ")[2];
    const free = (files) => [...files].every((f) => !pieces[f + rank]);
    if (rights.includes(color === "w" ? "K" : "k") && free("fg")) add(6, rank);
    if (rights.includes(color === "w" ? "Q" : "q") && free("bcd")) add(2, rank);
  } else {
    if (kind !== "B") slide(straight);
    if (kind !== "R") slide(diagonal);
  }
  return found.map((to) => ({ to, promotion: kind === "P" && (to[1] === "8" || to[1] === "1") }));
}

export class Board {
  // onMove(uci) is called when the user plays a legal move. onPremove(uci or null) is
  // called when they line one up, or call it off, while the opponent is thinking.
  constructor({ onMove = null, onPremove = null } = {}) {
    this.onMove = onMove;
    this.onPremove = onPremove;
    this.flipped = false;
    this.enabled = false;
    this.picked = null;
    this.targets = [];
    this.state = { fen: "8/8/8/8/8/8/8/8 w - - 0 1" };
    this.pieces = new Map(); // square -> {code, node}
    this.grid = h("div", { class: "squares" });
    this.layer = h("div", { class: "pieces", "aria-hidden": "true" });
    this.overlay = svg("svg", { class: "arrows", viewBox: "0 0 8 8", "aria-hidden": "true" });
    this.element = h("div", { class: "board" }, this.grid, this.layer, this.overlay);
    if (onMove) {
      this.grid.addEventListener("pointerdown", (e) => this.press(e));
      this.grid.addEventListener("click", (e) => this.click(e));
    }
    this.buildSquares();
  }

  // state: {fen, last: uci, mark: {square, kind}, arrow: uci, better: uci,
  //   play: may the user move, waiting: the user's colour while the opponent thinks,
  //   premove: uci already lined up}
  show(state) {
    const held = this.state.waiting && this.pieces.get(this.picked)?.code[0] === this.state.waiting;
    const keep = held ? this.picked : null;
    this.state = state;
    this.enabled = Boolean(this.onMove && (state.play || state.waiting));
    this.element.classList.toggle("live", this.enabled);
    this.clearPick();
    this.placePieces();
    // A piece picked up while waiting stays picked once it's the user's turn.
    if (!keep || !this.enabled || !this.pick(keep)) this.paint();
  }

  flip() {
    this.flipped = !this.flipped;
    this.buildSquares();
    for (const [square, piece] of this.pieces) this.place(piece.node, square);
    this.paint();
  }

  xy(square) {
    const x = FILES.indexOf(square[0]);
    const y = 8 - Number(square[1]);
    return this.flipped ? [7 - x, 7 - y] : [x, y];
  }

  buildSquares() {
    this.squares = new Map();
    const nodes = [];
    for (let i = 0; i < 64; i++) {
      const n = this.flipped ? 63 - i : i;
      const square = FILES[n % 8] + (8 - Math.floor(n / 8));
      const dark = ((n % 8) + Math.floor(n / 8)) % 2 === 1;
      const node = h(
        this.onMove ? "button" : "div",
        { class: `sq ${dark ? "dark" : "light"}`, "data-square": square, type: this.onMove && "button" },
        i >= 56 && h("span", { class: "file" }, square[0]),
        i % 8 === 0 && h("span", { class: "rank" }, square[1]),
      );
      this.squares.set(square, node);
      nodes.push(node);
    }
    this.grid.replaceChildren(...nodes);
  }

  place(node, square) {
    const [x, y] = this.xy(square);
    node.style.transform = `translate(${x * 100}%, ${y * 100}%)`;
  }

  // Keeps piece elements alive between positions, so CSS can slide them across.
  placePieces() {
    const wanted = piecesOf(this.state.fen);
    const old = this.pieces;
    const next = new Map();
    for (const [square, code] of Object.entries(wanted)) {
      if (old.get(square)?.code === code) {
        next.set(square, old.get(square));
        old.delete(square);
      }
    }
    const missing = Object.entries(wanted).filter(([square]) => !next.has(square));
    const { last } = this.state;
    const distance = (a, b) =>
      Math.hypot(FILES.indexOf(a[0]) - FILES.indexOf(b[0]), Number(a[1]) - Number(b[1]));
    for (const [square, code] of missing) {
      // The piece that came here: same kind, or a pawn that promoted.
      let from = [...old.keys()]
        .filter((s) => old.get(s).code === code)
        .sort((a, b) => distance(a, square) - distance(b, square))[0];
      if (last && last.slice(2, 4) === square && old.get(last.slice(0, 2))?.code[0] === code[0])
        from = last.slice(0, 2);
      let node;
      if (from) {
        node = old.get(from).node;
        if (old.get(from).code !== code) node.src = `pieces/${code}.svg`;
        old.delete(from);
        this.layer.append(node); // the moving piece slides over the others
        node.getBoundingClientRect(); // re-adding an element restarts it: settle first
        this.place(node, square);
      } else {
        node = h("img", { class: "piece", src: `pieces/${code}.svg`, alt: "", draggable: "false" });
        this.place(node, square);
        this.layer.append(node);
      }
      next.set(square, { code, node });
    }
    for (const { node } of old.values()) {
      node.classList.add("gone");
      setTimeout(() => node.remove(), 200);
    }
    this.pieces = next;
  }

  paint() {
    const { last, mark, arrow, better, premove } = this.state;
    for (const [square, node] of this.squares) {
      const code = this.pieces.get(square)?.code;
      const on = (name, test) => node.classList.toggle(name, Boolean(test));
      on("last", last && (last.slice(0, 2) === square || last.slice(2, 4) === square));
      on("picked", this.picked === square);
      on("premove", premove && (premove.slice(0, 2) === square || premove.slice(2, 4) === square));
      on("target", this.targets.some((m) => m.to === square));
      on("occupied", code);
      if (this.onMove) {
        const name = code && `${code[0] === "w" ? "white" : "black"} ${NAMES[code[1]]}`;
        node.setAttribute("aria-label", name ? `${square}, ${name}` : square);
        node.disabled = !this.enabled;
      }
    }
    const badge =
      mark && h("span", { class: `mark k-${mark.kind}` }, CLASSES[mark.kind][0]);
    this.badge?.remove();
    this.badge = badge;
    if (badge) {
      const [x, y] = this.xy(mark.square);
      badge.style.left = `${(x + 1) * 12.5}%`;
      badge.style.top = `${y * 12.5}%`;
      this.element.append(badge);
    }
    this.overlay.replaceChildren(
      ...(arrow ? [this.arrow(arrow)] : []),
      ...(better ? [this.arrow(better, "better")] : []),
    );
  }

  arrow(uci, kind = "") {
    const [x1, y1] = this.xy(uci.slice(0, 2)).map((v) => v + 0.5);
    const [x2, y2] = this.xy(uci.slice(2, 4)).map((v) => v + 0.5);
    const length = Math.hypot(x2 - x1, y2 - y1);
    const [ux, uy] = [(x2 - x1) / length, (y2 - y1) / length];
    const at = (along, side) => `${x1 + ux * along - uy * side},${y1 + uy * along + ux * side}`;
    const [w, head, tip] = [0.08, 0.22, length - 0.1];
    const neck = tip - 0.34;
    const points = [
      at(0.3, w), at(neck, w), at(neck, head), at(tip, 0), at(neck, -head), at(neck, -w), at(0.3, -w),
    ];
    return svg("polygon", { points: points.join(" "), class: `arrow ${kind}` });
  }

  clearPick() {
    this.picked = null;
    this.targets = [];
  }

  pick(square) {
    const { fen, waiting } = this.state;
    if (this.pieces.get(square)?.code[0] !== (waiting || fen.split(" ")[1])) return false;
    this.picked = square;
    this.targets = waiting ? premoves(fen, square) : new Chess(fen).moves({ square, verbose: true });
    this.paint();
    return true;
  }

  async tryTo(square) {
    const move = this.targets.find((m) => m.to === square);
    if (!move) return false;
    const from = this.picked;
    const promotes = Boolean(move.promotion);
    this.clearPick();
    this.paint();
    if (this.state.waiting) {
      this.onPremove(from + square + (promotes ? "q" : ""));
      return true;
    }
    const choice = promotes ? await this.askPromotion(square) : "";
    if (choice !== null) this.onMove(from + square + choice);
    return true;
  }

  askPromotion(square) {
    const color = this.state.fen.split(" ")[1];
    return new Promise((resolve) => {
      const done = (choice) => {
        box.remove();
        resolve(choice);
      };
      const box = h(
        "div",
        { class: "promotion", role: "dialog", "aria-label": "Promote to" },
        ["q", "r", "b", "n"].map((p) =>
          h(
            "button",
            { onclick: () => done(p), "aria-label": NAMES[p.toUpperCase()] },
            h("img", { src: `pieces/${color}${p.toUpperCase()}.svg`, alt: "" }),
          ),
        ),
        h("button", { onclick: () => done(null) }, "Cancel"),
      );
      this.element.append(box);
      box.querySelector("button").focus();
    });
  }

  // Clicking works for mouse, touch and keyboard: choose a piece, then a square.
  click(event) {
    if (!this.enabled || this.dragged) return void (this.dragged = false);
    const square = event.target.closest("[data-square]")?.dataset.square;
    if (!square) return;
    if (this.state.premove) this.onPremove(null); // any click calls it off
    if (event.detail === 0 || !this.pressedPick) {
      // keyboard, or a second click
      if (this.picked === square) {
        this.clearPick();
        this.paint();
      } else if (!this.targets.some((m) => m.to === square)) {
        if (!this.pick(square)) {
          this.clearPick();
          this.paint();
        }
      } else this.tryTo(square);
    }
    this.pressedPick = false;
  }

  // Dragging: the piece follows the pointer and lands where it is let go.
  press(event) {
    this.dragged = false;
    this.pressedPick = false;
    if (!this.enabled || event.button > 0) return;
    const square = event.target.closest("[data-square]")?.dataset.square;
    if (!square || this.picked === square || this.targets.some((m) => m.to === square)) return;
    if (!this.pick(square)) return;
    this.pressedPick = true;
    const { node } = this.pieces.get(square);
    const box = this.element.getBoundingClientRect();
    const size = box.width / 8;
    const start = [event.clientX, event.clientY];
    const move = (e) => {
      if (!this.dragged && Math.hypot(e.clientX - start[0], e.clientY - start[1]) < 5) return;
      this.dragged = true;
      node.classList.add("held");
      const [x, y] = [e.clientX - box.left - size / 2, e.clientY - box.top - size / 2];
      node.style.transform = `translate(${x}px, ${y}px)`;
    };
    const stop = (e) => {
      removeEventListener("pointermove", move);
      removeEventListener("pointerup", stop);
      removeEventListener("pointercancel", stop);
      if (!this.dragged) return;
      setTimeout(() => (this.dragged = false)); // after the click that follows
      const col = Math.floor((e.clientX - box.left) / size);
      const row = Math.floor((e.clientY - box.top) / size);
      const inside = col >= 0 && col < 8 && row >= 0 && row < 8;
      const target = inside
        ? FILES[this.flipped ? 7 - col : col] + (this.flipped ? row + 1 : 8 - row)
        : null;
      this.place(node, square);
      const legal = e.type === "pointerup" && this.targets.some((m) => m.to === target);
      if (legal) {
        if (!this.state.waiting) this.place(node, target); // already there: no slide back first
        this.tryTo(target);
      } else {
        this.clearPick();
        this.paint();
      }
      requestAnimationFrame(() => node.classList.remove("held"));
    };
    addEventListener("pointermove", move);
    addEventListener("pointerup", stop);
    addEventListener("pointercancel", stop);
  }
}
