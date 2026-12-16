import { CLASSES, h, svg } from "./dom.js";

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

export class Board {
  constructor() {
    this.flipped = false;
    this.onMove = null; // set to let the user enter a move: (uci) => void
    this.picked = null;
    this.state = { fen: "8/8/8/8/8/8/8/8 w - - 0 1" };
    this.grid = h("div", { class: "squares" });
    this.overlay = svg("svg", { class: "arrows", viewBox: "0 0 8 8", "aria-hidden": "true" });
    this.element = h("div", { class: "board" }, this.grid, this.overlay);
  }

  // state: {fen, last: uci, mark: {square, kind}, arrows: [{uci, rank}]}
  show(state) {
    this.state = state;
    this.picked = null;
    this.draw();
  }

  flip() {
    this.flipped = !this.flipped;
    this.draw();
  }

  xy(square) {
    const x = FILES.indexOf(square[0]);
    const y = 8 - Number(square[1]);
    return this.flipped ? [7 - x, 7 - y] : [x, y];
  }

  draw() {
    const { fen, last, mark, arrows = [] } = this.state;
    const pieces = piecesOf(fen);
    const squares = [];
    for (let i = 0; i < 64; i++) {
      const n = this.flipped ? 63 - i : i;
      const square = FILES[n % 8] + (8 - Math.floor(n / 8));
      const piece = pieces[square];
      const dark = ((n % 8) + Math.floor(n / 8)) % 2 === 1;
      const classes = ["sq", dark ? "dark" : "light"];
      if (last && (last.slice(0, 2) === square || last.slice(2, 4) === square)) classes.push("last");
      if (this.picked === square) classes.push("picked");
      const label = piece
        ? `${square}, ${piece[0] === "w" ? "white" : "black"} ${NAMES[piece[1]]}`
        : square;
      squares.push(
        h(
          this.onMove ? "button" : "div",
          {
            class: classes.join(" "),
            "aria-label": this.onMove ? label : null,
            "data-square": square,
            onclick: this.onMove ? () => this.pick(square, piece) : null,
          },
          i >= 56 && h("span", { class: "file" }, square[0]),
          i % 8 === 0 && h("span", { class: "rank" }, square[1]),
          piece && h("img", { src: `pieces/${piece}.svg`, alt: "", draggable: "false" }),
          mark?.square === square &&
            h("span", { class: `mark k-${mark.kind}` }, CLASSES[mark.kind][0]),
        ),
      );
    }
    this.grid.replaceChildren(...squares);
    this.overlay.replaceChildren(...arrows.map((a) => this.arrow(a)).reverse());
  }

  arrow({ uci, rank }) {
    const [x1, y1] = this.xy(uci.slice(0, 2)).map((v) => v + 0.5);
    const [x2, y2] = this.xy(uci.slice(2, 4)).map((v) => v + 0.5);
    const length = Math.hypot(x2 - x1, y2 - y1);
    const [ux, uy] = [(x2 - x1) / length, (y2 - y1) / length];
    const w = rank === 0 ? 0.09 : 0.055;
    const head = w * 2.6;
    const at = (along, side) =>
      `${x1 + ux * along - uy * side},${y1 + uy * along + ux * side}`;
    const neck = length - 0.12 - head * 1.5;
    const points = [
      at(0.28, w),
      at(neck, w),
      at(neck, head),
      at(length - 0.12, 0),
      at(neck, -head),
      at(neck, -w),
      at(0.28, -w),
    ];
    return svg("polygon", { points: points.join(" "), class: `arrow r${rank}` });
  }

  pick(square, piece) {
    const turn = this.state.fen.split(" ")[1];
    if (piece && piece[0] === turn) {
      this.picked = this.picked === square ? null : square;
      this.draw();
      this.grid.querySelector(`[data-square=${square}]`).focus();
    } else if (this.picked) {
      const from = this.picked;
      const pawn = piecesOf(this.state.fen)[from][1] === "P";
      const promotes = pawn && "18".includes(square[1]);
      this.picked = null;
      this.onMove(from + square + (promotes ? "q" : ""));
    }
  }
}
