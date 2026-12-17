const svgNamespace = "http://www.w3.org/2000/svg";
const files = "abcdefgh";

type BoardArrow = { from: string; to: string };
type BoardGesture = {
  pointer: number;
  button: number;
  from: string;
  to?: string;
  piece?: SVGSVGElement;
  ghost?: SVGSVGElement;
};

function squareCenter(square: string, flipped: boolean) {
  const file = files.indexOf(square[0]);
  const rank = Number(square[1]) - 1;
  return [
    flipped ? 7 - file + 0.5 : file + 0.5,
    (flipped ? rank : 7 - rank) + 0.5,
  ];
}

export function positionArrow(
  arrow: SVGPolygonElement,
  from: string,
  to: string,
  flipped: boolean,
) {
  const [x1, y1] = squareCenter(from, flipped);
  const [x2, y2] = squareCenter(to, flipped);
  const length = Math.hypot(x2 - x1, y2 - y1);
  const angle = Math.atan2(y2 - y1, x2 - x1) * (180 / Math.PI);
  const headBase = length - 0.36;
  const shaftHalfWidth = 0.065;
  const headHalfWidth = 0.21;
  const outline = [
    [0, -shaftHalfWidth],
    [headBase, -shaftHalfWidth],
    [headBase, -headHalfWidth],
    [length, 0],
    [headBase, headHalfWidth],
    [headBase, shaftHalfWidth],
    [0, shaftHalfWidth],
  ];
  arrow.setAttribute("points", outline.map(([x, y]) => `${x},${y}`).join(" "));
  arrow.setAttribute("transform", `translate(${x1} ${y1}) rotate(${angle})`);
}

export function pieceLayout(fen: string) {
  return fen
    .split(" ")[0]
    .replace(/[1-8]/g, (n) => " ".repeat(+n))
    .replaceAll("/", "");
}

export function moveInSetup(fen: string, from: string, to: string) {
  const cells = [...pieceLayout(fen)];
  const index = (square: string) =>
    (8 - Number(square[1])) * 8 + files.indexOf(square[0]);
  const source = index(from);
  cells[index(to)] = cells[source];
  cells[source] = " ";
  const ranks = [];
  for (let rank = 0; rank < 8; rank++) {
    ranks.push(
      cells
        .slice(rank * 8, rank * 8 + 8)
        .join("")
        .replace(/ +/g, (empty) => String(empty.length)),
    );
  }
  return [ranks.join("/"), ...fen.split(" ").slice(1)].join(" ");
}

export function bindBoardGestures(
  board: HTMLElement,
  marksLayer: SVGGElement,
  onMove: (from: string, to: string, piece: string) => void,
  onMarksChange: () => void,
) {
  const arrows = new Map<string, BoardArrow>();
  const circles = new Set<string>();
  let gesture: BoardGesture | undefined;
  let flipped = false;

  function draw() {
    marksLayer.replaceChildren();
    for (const square of circles) {
      const [x, y] = squareCenter(square, flipped);
      const circle = document.createElementNS(svgNamespace, "circle");
      circle.dataset.circle = square;
      circle.setAttribute("cx", String(x));
      circle.setAttribute("cy", String(y));
      circle.setAttribute("r", "0.44");
      circle.setAttribute("fill", "none");
      circle.setAttribute("stroke", "currentColor");
      circle.setAttribute("stroke-width", "0.07");
      marksLayer.append(circle);
    }
    const active = gesture?.button === 2 ? gesture : undefined;
    const visibleArrows = [...arrows.values()];
    if (active?.to && active.from !== active.to)
      visibleArrows.push({ from: active.from, to: active.to });
    for (const { from, to } of visibleArrows) {
      const arrow = document.createElementNS(svgNamespace, "polygon");
      positionArrow(arrow, from, to, flipped);
      arrow.dataset.from = from;
      arrow.dataset.to = to;
      marksLayer.append(arrow);
    }
  }

  function squareAt(x: number, y: number) {
    const square = document
      .elementFromPoint(x, y)
      ?.closest<HTMLElement>("[data-square]");
    return square && board.contains(square) ? square : undefined;
  }

  function finish() {
    gesture?.piece?.classList.remove("pickedUp");
    gesture?.ghost?.remove();
    gesture = undefined;
    draw();
  }

  const hasMarks = () => arrows.size > 0 || circles.size > 0;

  function clear() {
    arrows.clear();
    circles.clear();
    finish();
  }

  board.addEventListener("contextmenu", (event) => event.preventDefault());
  board.addEventListener("pointerdown", (event) => {
    if (gesture || (event.button !== 0 && event.button !== 2)) return;
    const square = squareAt(event.clientX, event.clientY);
    const clearedMarks = event.button === 0 && hasMarks();
    if (clearedMarks) clear();
    const from = square?.dataset.square;
    const piece =
      event.button === 0
        ? square?.querySelector<SVGSVGElement>(".piece")
        : null;
    if (!from || (event.button === 0 && !piece)) {
      if (clearedMarks) onMarksChange();
      return;
    }
    if (event.pointerType === "mouse") event.preventDefault();
    gesture = {
      pointer: event.pointerId,
      button: event.button,
      from,
      piece: piece ?? undefined,
    };
    board.setPointerCapture(event.pointerId);
    if (piece) {
      const { width, height } = piece.getBoundingClientRect();
      const ghost = piece.cloneNode(true) as SVGSVGElement;
      ghost.classList.add("draggedPiece");
      ghost.style.width = `${width}px`;
      ghost.style.height = `${height}px`;
      ghost.style.left = `${event.clientX}px`;
      ghost.style.top = `${event.clientY}px`;
      piece.classList.add("pickedUp");
      document.body.append(ghost);
      gesture.ghost = ghost;
    }
  });
  board.addEventListener("pointermove", (event) => {
    if (!gesture || event.pointerId !== gesture.pointer) return;
    if (gesture.button === 2) {
      gesture.to = squareAt(event.clientX, event.clientY)?.dataset.square;
      draw();
      return;
    }
    if (gesture.ghost) {
      gesture.ghost.style.left = `${event.clientX}px`;
      gesture.ghost.style.top = `${event.clientY}px`;
    }
  });
  board.addEventListener("pointerup", (event) => {
    if (!gesture || event.pointerId !== gesture.pointer) return;
    const { button, from, piece } = gesture;
    const to = squareAt(event.clientX, event.clientY)?.dataset.square;
    finish();
    // Hiding the return button can scroll the page. Resolve the drop square first.
    if (button === 0) onMarksChange();
    if (!to) return;
    if (button === 2) {
      if (from === to) {
        if (!circles.delete(from)) circles.add(from);
      } else {
        const key = from + to;
        if (!arrows.delete(key)) arrows.set(key, { from, to });
      }
      draw();
      onMarksChange();
    } else if (to !== from && piece?.dataset.piece) {
      onMove(from, to, piece.dataset.piece);
    }
  });
  for (const event of ["pointercancel", "lostpointercapture"]) {
    board.addEventListener(event, () => {
      if (!gesture) return;
      finish();
      onMarksChange();
    });
  }

  return {
    hasMarks,
    clear,
    orient(reverse: boolean) {
      flipped = reverse;
      draw();
    },
  };
}
