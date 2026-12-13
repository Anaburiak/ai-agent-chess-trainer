const svgNamespace = "http://www.w3.org/2000/svg";
const files = "abcdefgh";
function squareCenter(square, flipped) {
    const file = files.indexOf(square[0]);
    const rank = Number(square[1]) - 1;
    return [
        flipped ? 7 - file + 0.5 : file + 0.5,
        (flipped ? rank : 7 - rank) + 0.5,
    ];
}
export function positionArrow(arrow, from, to, flipped) {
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
export function pieceLayout(fen) {
    return fen
        .split(" ")[0]
        .replace(/[1-8]/g, (n) => " ".repeat(+n))
        .replaceAll("/", "");
}
export function moveInSetup(fen, from, to) {
    const cells = [...pieceLayout(fen)];
    const index = (square) => (8 - Number(square[1])) * 8 + files.indexOf(square[0]);
    const source = index(from);
    cells[index(to)] = cells[source];
    cells[source] = " ";
    const ranks = [];
    for (let rank = 0; rank < 8; rank++) {
        ranks.push(cells
            .slice(rank * 8, rank * 8 + 8)
            .join("")
            .replace(/ +/g, (empty) => String(empty.length)));
    }
    return [ranks.join("/"), ...fen.split(" ").slice(1)].join(" ");
}
export function bindBoardGestures(board, arrowsLayer, onMove, onArrowsChange) {
    const arrows = new Map();
    let gesture;
    let flipped = false;
    function draw() {
        arrowsLayer.replaceChildren();
        const active = gesture?.button === 2 ? gesture : undefined;
        const marks = [...arrows.values()];
        if (active?.to && active.from !== active.to)
            marks.push({ from: active.from, to: active.to });
        for (const { from, to } of marks) {
            const arrow = document.createElementNS(svgNamespace, "polygon");
            positionArrow(arrow, from, to, flipped);
            arrow.dataset.from = from;
            arrow.dataset.to = to;
            arrowsLayer.append(arrow);
        }
    }
    function squareAt(x, y) {
        const square = document
            .elementFromPoint(x, y)
            ?.closest("[data-square]");
        return square && board.contains(square) ? square : undefined;
    }
    function finish() {
        gesture?.piece?.classList.remove("pickedUp");
        gesture?.ghost?.remove();
        gesture = undefined;
        draw();
    }
    board.addEventListener("contextmenu", (event) => event.preventDefault());
    board.addEventListener("pointerdown", (event) => {
        if (gesture || (event.button !== 0 && event.button !== 2))
            return;
        const square = squareAt(event.clientX, event.clientY);
        if (event.button === 0 && arrows.size) {
            arrows.clear();
            draw();
            onArrowsChange();
        }
        const from = square?.dataset.square;
        const piece = square?.querySelector(".piece");
        if (!from || (event.button === 0 && !piece))
            return;
        if (event.pointerType === "mouse")
            event.preventDefault();
        gesture = {
            pointer: event.pointerId,
            button: event.button,
            from,
            piece: event.button === 0 ? (piece ?? undefined) : undefined,
            startX: event.clientX,
            startY: event.clientY,
        };
        board.setPointerCapture(event.pointerId);
    });
    board.addEventListener("pointermove", (event) => {
        if (!gesture || event.pointerId !== gesture.pointer)
            return;
        if (gesture.button === 2) {
            gesture.to = squareAt(event.clientX, event.clientY)?.dataset.square;
            draw();
            return;
        }
        if (!gesture.ghost && gesture.piece) {
            if (Math.hypot(event.clientX - gesture.startX, event.clientY - gesture.startY) < 4)
                return;
            const size = gesture.piece.getBoundingClientRect().width;
            gesture.ghost = gesture.piece.cloneNode(true);
            gesture.piece.classList.add("pickedUp");
            gesture.ghost.classList.add("draggedPiece");
            gesture.ghost.style.width = gesture.ghost.style.height = size + "px";
            document.body.append(gesture.ghost);
        }
        if (gesture.ghost) {
            gesture.ghost.style.left = event.clientX + "px";
            gesture.ghost.style.top = event.clientY + "px";
        }
    });
    board.addEventListener("pointerup", (event) => {
        if (!gesture || event.pointerId !== gesture.pointer)
            return;
        const { button, from, piece } = gesture;
        const to = squareAt(event.clientX, event.clientY)?.dataset.square;
        finish();
        if (!to || to === from)
            return;
        if (button === 2) {
            const key = from + to;
            if (!arrows.delete(key))
                arrows.set(key, { from, to });
            draw();
            onArrowsChange();
        }
        else if (piece?.dataset.piece) {
            onMove(from, to, piece.dataset.piece);
        }
    });
    for (const event of ["pointercancel", "lostpointercapture"]) {
        board.addEventListener(event, () => {
            if (gesture)
                finish();
        });
    }
    return {
        hasArrows: () => arrows.size > 0,
        clear() {
            arrows.clear();
            finish();
        },
        orient(reverse) {
            flipped = reverse;
            draw();
        },
    };
}
