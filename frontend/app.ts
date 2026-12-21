import {
  bindBoardGestures,
  moveInSetup,
  pieceLayout,
  positionArrow,
} from "./board.js";
import { type KeyMoments, renderReview } from "./review.js";

// API responses

type GameMetadata = {
  white: string;
  black: string;
  event: string;
  source: string;
  result: string;
  time_control?: string | null;
  initial_comment?: string | null;
};
type Score = {
  cp: number | null;
  mate: number | null;
  mate_winning: boolean | null;
};
type Line = { white: Score; pv_uci: string[]; pv_san: string[] };
type Position = { lines: Line[]; terminal: string | null };
type Move = {
  ply: number;
  move_number: number;
  color: string;
  fen_before: string;
  fen_after: string;
  san: string;
  uci: string;
  cpl: number | null;
  classification: string | null;
  quality?: string;
  quality_label?: string;
  player_before?: Score;
  player_after?: Score;
  before?: Position;
  after?: Position;
  comment?: string | null;
  clock_seconds?: number | null;
};
type GameSummary = { game_id: string; metadata: GameMetadata; demo: boolean };
type Game = GameSummary & { initial_fen: string; moves: Move[] };
type AnalysisStatus = {
  status: string;
  done?: number;
  total?: number;
  error?: string;
  moves?: Move[];
  key_moments?: KeyMoments;
};
// DOM and HTTP helpers

const elementById = <T extends HTMLElement = HTMLElement>(id: string) =>
  document.getElementById(id) as T;
const createButton = (label: string, onClick: () => void, className = "") => {
  const button = document.createElement("button");
  button.textContent = label;
  button.className = className;
  button.onclick = onClick;
  return button;
};
const selectedAnalysisMode = () => elementById<HTMLSelectElement>("mode").value;
// Open game and board navigation

let game: Game | null = null;
let displayedMoves: Move[] = [];
let keyMoments: KeyMoments = {};
let selectedPly = 0;
let flipped = false;
let gameRevision = 0;
let trainerConnected = false;
let engineBusy = false;
let selectReviewPly: ((ply: number) => void) | undefined;

let previewPositions: string[] = [];
let previewMoves: string[] = [];
let previewStep = 0;
let freePosition: string | null = null;
let returnPly: number | null = null;
let boardRevision = 0;

const showAnalysisStatus = (text: string) => {
  elementById("status").textContent = text;
};
async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok)
    throw Object.assign(
      new Error(
        typeof data.detail === "string" ? data.detail : "Ошибка запроса",
      ),
      { status: response.status },
    );
  return data;
}
function reportAsyncErrors(action: () => Promise<void>) {
  return () => {
    action().catch((e) => showAnalysisStatus(String(e.message)));
  };
}
const boardGestures = bindBoardGestures(
  elementById("board"),
  document.querySelector<SVGGElement>("#drawnMarks")!,
  (from, to, piece) => void playOnBoard(from, to, piece),
  updateBoardControls,
);

function updateBoardControls() {
  elementById("back").hidden =
    !game ||
    (!previewPositions.length && !freePosition && !boardGestures.hasMarks());
}

function clearBoardChanges() {
  boardRevision++;
  previewPositions = [];
  previewMoves = [];
  previewStep = 0;
  freePosition = null;
  returnPly = null;
  boardGestures.clear();
  elementById("boardMessage").textContent = "";
}

function jumpToGamePly(ply: number) {
  clearBoardChanges();
  navigate(ply);
}

function currentFen() {
  return (
    freePosition ??
    (previewPositions.length
      ? previewPositions[previewStep]
      : game?.moves[selectedPly - 1]?.fen_after || game!.initial_fen)
  );
}

function showVariation(
  ply: number,
  positions: string[],
  moves: string[],
  step: number,
) {
  boardRevision++;
  returnPly ??= selectedPly;
  freePosition = null;
  selectedPly = ply;
  previewPositions = positions;
  previewMoves = moves;
  previewStep = step;
  elementById("boardMessage").textContent = "";
  renderGame();
}

function showSetupPosition(fen: string) {
  boardRevision++;
  returnPly ??= selectedPly;
  freePosition = fen;
  elementById("boardMessage").textContent = "";
  renderGame();
}

function choosePromotion(): Promise<string> {
  const picker = elementById<HTMLDialogElement>("promotion");
  return new Promise((resolve) => {
    picker.returnValue = "";
    picker.addEventListener("close", () => resolve(picker.returnValue), {
      once: true,
    });
    picker.showModal();
  });
}

async function playOnBoard(from: string, to: string, piece: string) {
  if (!game) return;
  const message = elementById("boardMessage");
  message.textContent = "";
  const fen = currentFen();
  const prefix = previewPositions.length
    ? previewMoves.slice(0, previewStep)
    : [];
  const white = piece === piece.toUpperCase();
  if (
    freePosition ||
    (fen.split(" ")[1] === "w") !== white ||
    prefix.length >= 64
  ) {
    showSetupPosition(moveInSetup(fen, from, to));
    return;
  }
  const ticket = ++boardRevision;
  const positions = previewPositions.length
    ? previewPositions.slice(0, previewStep + 1)
    : [fen];
  try {
    let promotion = "";
    if (
      piece.toLowerCase() === "p" &&
      from[1] === (white ? "7" : "2") &&
      to[1] === (white ? "8" : "1") &&
      Math.abs(from.charCodeAt(0) - to.charCodeAt(0)) <= 1
    ) {
      promotion = await choosePromotion();
      if (!promotion || ticket !== boardRevision) return;
    }
    const uci = from + to + promotion;
    const result = await request<{ positions: string[] }>("/api/variation", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ fen, moves: [uci] }),
    });
    if (ticket === boardRevision) {
      boardGestures.clear();
      showVariation(
        selectedPly,
        [...positions, ...result.positions],
        [...prefix, uci],
        prefix.length + 1,
      );
    }
  } catch (error) {
    if (ticket !== boardRevision) return;
    if (error instanceof Error && "status" in error && error.status === 400) {
      boardGestures.clear();
      showSetupPosition(moveInSetup(fen, from, to));
    } else
      message.textContent =
        error instanceof Error ? error.message : "Не удалось сделать ход.";
  }
}
// Board and move badges

const pieceNames: Record<string, string> = {
  k: "король",
  q: "ферзь",
  r: "ладья",
  b: "слон",
  n: "конь",
  p: "пешка",
};
function makePiece(letter: string) {
  const ns = "http://www.w3.org/2000/svg";
  const type = letter.toLowerCase(),
    white = letter !== type;
  const piece = document.createElementNS(ns, "svg");
  piece.setAttribute("class", "piece");
  piece.dataset.piece = letter;
  piece.setAttribute("viewBox", "0 0 64 64");
  piece.setAttribute("role", "img");
  piece.setAttribute(
    "aria-label",
    pieceNames[type] + (white ? " белых" : " чёрных"),
  );
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "/pieces.svg#" + (white ? "w" : "b") + type);
  piece.append(use);
  return piece;
}
function createQualityBadge(move?: Move) {
  if (!move?.quality || !move.quality_label) return;
  const ns = "http://www.w3.org/2000/svg";
  const icon = document.createElementNS(ns, "svg");
  icon.setAttribute("class", "quality");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("role", "img");
  icon.setAttribute("aria-label", move.quality_label);
  const title = document.createElementNS(ns, "title");
  title.textContent = move.quality_label;
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", "/quality.svg#" + move.quality);
  icon.append(title, use);
  return icon;
}
function drawBoard(
  fen: string,
  lastMoveUci: string,
  bestMoveUci: string,
  move?: Move,
) {
  const files = "abcdefgh";
  const board = elementById("board");
  board.replaceChildren();
  const cells = pieceLayout(fen);
  for (let i = 0; i < 64; i++) {
    const squareIndex = flipped ? 63 - i : i;
    const x = squareIndex % 8;
    const y = Math.floor(squareIndex / 8);
    const rank = 8 - y;
    const square = files[x] + rank;
    const node = document.createElement("div");
    const pieceLetter = cells[squareIndex];
    node.className =
      "square" +
      ((x + y) % 2 ? " dark" : "") +
      (lastMoveUci.match(/.{2}/g)?.includes(square) ? " last" : "");
    node.dataset.square = square;
    if (pieceLetter !== " ") {
      node.append(makePiece(pieceLetter));
    }
    for (const [visible, value, cls] of [
      [i % 8 === 0, String(rank), "rank"],
      [i >= 56, files[x], "file"],
    ] as const) {
      if (visible) {
        const label = document.createElement("span");
        label.className = "coord " + cls;
        label.textContent = value;
        node.append(label);
      }
    }
    const marker =
      square === lastMoveUci.slice(2, 4) ? createQualityBadge(move) : undefined;
    if (marker) node.append(marker);
    board.append(node);
  }
  const engineArrow =
    document.querySelector<SVGPolygonElement>("#engineArrow")!;
  engineArrow.style.display = bestMoveUci ? "" : "none";
  if (bestMoveUci)
    positionArrow(
      engineArrow,
      bestMoveUci.slice(0, 2),
      bestMoveUci.slice(2, 4),
      flipped,
    );
  boardGestures.orient(flipped);
}
function displayScore(s?: Score) {
  if (!s) return "—";
  if (s.cp !== null) return (s.cp > 0 ? "+" : "") + (s.cp / 100).toFixed(2);
  return (
    (s.mate_winning ? "Белые" : "Чёрные") +
    " · мат" +
    (s.mate ? " в " + Math.abs(s.mate) : "")
  );
}
function formatClock(seconds: number) {
  const full = Math.floor(seconds);
  return [Math.floor(full / 3600), Math.floor(full / 60) % 60, full % 60]
    .map((part) => String(part).padStart(2, "0"))
    .join(":");
}
function navigate(n: number) {
  if (!game || freePosition) return;
  boardRevision++;
  elementById("boardMessage").textContent = "";
  if (previewPositions.length)
    previewStep = Math.max(0, Math.min(previewPositions.length - 1, n));
  else selectedPly = Math.max(0, Math.min(game.moves.length, n));
  renderGame();
}
function renderGame() {
  refreshCoach();
  updateBoardControls();
  elementById("overview").hidden = !game;
  elementById("overviewLink").hidden = !game;
  if (game) selectReviewPly?.(selectedPly);
  elementById("moveCount").textContent = displayedMoves.length
    ? displayedMoves.length + " полуходов"
    : "";
  elementById("topPlayer").textContent =
    game?.metadata[flipped ? "white" : "black"] || "";
  elementById("bottomPlayer").textContent =
    game?.metadata[flipped ? "black" : "white"] || "";
  elementById("topDisc").style.background = flipped ? "#efe4d2" : "#151419";
  elementById("bottomDisc").style.background = flipped ? "#151419" : "#efe4d2";
  if (!game) {
    elementById("board").replaceChildren();
    elementById("history").replaceChildren();
    selectReviewPly = undefined;
    elementById("decision").textContent = "";
    document.querySelector<SVGPolygonElement>("#engineArrow")!.style.display =
      "none";
    elementById("export").hidden = true;
    elementById("exportPgn").hidden = true;
    elementById<HTMLButtonElement>("ask").disabled = true;
    elementById<HTMLInputElement>("question").disabled = true;
    elementById("balance").style.height = "50%";
    return;
  }
  const move = displayedMoves[selectedPly - 1];
  const annotation = elementById("moveAnnotation");
  const clock = move?.clock_seconds;
  const comment = move?.comment?.replace(/\[%clk\s+[^\]]+\]/gi, "").trim();
  annotation.textContent = [
    clock == null ? "" : `На часах ${formatClock(clock)}`,
    comment || (selectedPly === 0 ? game.metadata.initial_comment : ""),
  ]
    .filter(Boolean)
    .join(" · ");
  const positionAnalysis = selectedPly
    ? move?.after
    : displayedMoves[0]?.before;
  const bestLine = positionAnalysis?.lines[0];
  const isVariation = previewPositions.length > 0;
  const onGameBoard = !isVariation && !freePosition;
  const fen = currentFen();
  drawBoard(
    fen,
    freePosition
      ? ""
      : isVariation
        ? previewMoves[previewStep - 1] || ""
        : move?.uci || "",
    onGameBoard ? bestLine?.pv_uci[0] || "" : "",
    onGameBoard ? move : undefined,
  );
  for (const id of ["first", "prev", "next", "last"])
    elementById<HTMLButtonElement>(id).disabled = !!freePosition;
  elementById("counter").textContent = freePosition
    ? "Расстановка"
    : isVariation
      ? "Вариант " + previewStep + "/" + (previewPositions.length - 1)
      : selectedPly + " / " + displayedMoves.length;
  elementById("score").textContent = freePosition
    ? "Свободная расстановка"
    : isVariation
      ? "Просмотр варианта"
      : displayScore(bestLine?.white) + " · белые";
  elementById("decision").textContent =
    move?.before && onGameBoard
      ? [
          move.san,
          move.quality_label || move.classification,
          (move.color === "white" ? "Белые " : "Чёрные ") +
            displayScore(move.player_before) +
            " → " +
            displayScore(move.player_after),
          move.cpl === null ? "" : move.cpl + " cp потери",
          "Рекомендация до хода: " + (move.before.lines[0].pv_san[0] || "—"),
        ]
          .filter(Boolean)
          .join(" · ")
      : "";
  elementById("pv").textContent = onGameBoard
    ? bestLine?.pv_san.slice(0, 8).join(" ") || ""
    : "";
  const score = onGameBoard ? bestLine?.white : undefined;
  let evaluationPercent = 50;
  if (score) {
    evaluationPercent =
      score.cp === null
        ? score.mate_winning
          ? 100
          : 0
        : 50 + 45 * Math.tanh(score.cp / 350);
  }
  elementById("balance").style.height = evaluationPercent + "%";

  elementById("variants").replaceChildren();
  if (onGameBoard)
    positionAnalysis?.lines.forEach((variant, index) => {
      if (variant.pv_uci.length)
        elementById("variants").append(
          createButton(
            "Вариант " + (index + 1) + " · " + variant.pv_san[0],
            reportAsyncErrors(async () => {
              const ticket = ++boardRevision;
              const moves = variant.pv_uci.slice(0, 64);
              const result = await request<{ positions: string[] }>(
                "/api/variation",
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    fen,
                    moves,
                  }),
                },
              );
              if (ticket === boardRevision)
                showVariation(
                  selectedPly,
                  [fen, ...result.positions],
                  moves,
                  1,
                );
            }),
          ),
        );
    });
  const selected = elementById("history").querySelector(".current");
  selected?.classList.remove("current");
  const current = elementById("history").querySelector<HTMLElement>(
    '[data-ply="' + selectedPly + '"]',
  );
  current?.classList.add("current");
  if (current) {
    const view = elementById("history"),
      dy =
        current.getBoundingClientRect().top - view.getBoundingClientRect().top;
    if (dy < 0) view.scrollTop += dy;
    else if (dy + current.offsetHeight > view.clientHeight)
      view.scrollTop += dy + current.offsetHeight - view.clientHeight;
  }
}
// Move history and evaluation chart

function renderHistory() {
  const view = elementById("history");
  view.replaceChildren();
  let turn: HTMLElement | null = null;
  let moveNumber = -1;
  for (const move of displayedMoves) {
    if (move.move_number !== moveNumber) {
      moveNumber = move.move_number;
      turn = document.createElement("div");
      turn.className = "turn";
      const label = document.createElement("span");
      label.textContent = moveNumber + ".";
      turn.append(label);
      view.append(turn);
    }
    const moveButton = createButton(move.san, () => jumpToGamePly(move.ply));
    moveButton.style.gridColumn = move.color === "white" ? "2" : "3";
    moveButton.dataset.ply = String(move.ply);
    moveButton.title = move.quality_label || move.classification || move.san;
    const icon = createQualityBadge(move);
    if (icon) moveButton.append(icon);
    turn!.append(moveButton);
  }

  const analysisReady = displayedMoves.some((move) => move.before);
  elementById("export").hidden = !analysisReady;
  elementById("exportPgn").hidden = !analysisReady;
  elementById("studyReview").hidden = !analysisReady;
  elementById("studyReviewLink").hidden = !analysisReady;
  elementById("studyReviewOverviewLink").hidden = !analysisReady;
  elementById("studyReviewResult").replaceChildren();
  selectReviewPly = renderReview(
    elementById("stats"),
    displayedMoves,
    game?.metadata,
    keyMoments,
    jumpToGamePly,
  );
  selectReviewPly?.(selectedPly);
}
// Analysis polling and library

async function refreshAnalysis(ticket: number) {
  if (!game) return;
  const url =
    "/api/games/" + game.game_id + "/analysis?mode=" + selectedAnalysisMode();
  const result = await request<AnalysisStatus>(url);
  if (ticket !== gameRevision) return;
  engineBusy = result.status === "running";
  renderGame();
  showAnalysisStatus(
    result.status === "running"
      ? "Stockfish · " + result.done + " / " + result.total
      : result.status === "complete"
        ? "Анализ сохранён"
        : result.error || "",
  );
  if (result.moves) {
    displayedMoves = result.moves;
    keyMoments = result.key_moments ?? {};
    renderHistory();
    renderGame();
  }
  if (result.status === "running")
    setTimeout(() => {
      if (ticket === gameRevision)
        reportAsyncErrors(() => refreshAnalysis(ticket))();
    }, 550);
}
async function openGame(id: string) {
  const ticket = ++gameRevision;
  const next = await request<Game>("/api/games/" + id);
  if (ticket !== gameRevision) return;
  engineBusy = false;
  game = next;
  void openChat(id);
  displayedMoves = game.moves;
  keyMoments = {};
  selectedPly = 0;
  clearBoardChanges();
  showAnalysisStatus("");
  document
    .querySelectorAll(".gameLink")
    .forEach((b) =>
      b.classList.toggle("selected", (b as HTMLElement).dataset.id === id),
    );
  elementById("title").textContent =
    game.metadata.white + " — " + game.metadata.black;
  elementById("event").textContent =
    (game.demo ? "Демонстрационная партия · " : "") +
    (game.metadata.event || "Партия");
  elementById("source").textContent = [
    game.metadata.source,
    game.metadata.time_control
      ? `Контроль времени ${game.metadata.time_control}`
      : "",
  ]
    .filter(Boolean)
    .join(" · ");
  renderHistory();
  navigate(0);
  await refreshAnalysis(ticket);
}
async function loadGameLibrary(id?: string) {
  const games = await request<GameSummary[]>("/api/games");
  const list = elementById("library");
  list.replaceChildren();
  elementById("gameCount").textContent = String(games.length);
  for (const g of games) {
    const row = document.createElement("div");
    row.className = "libraryRow";
    const b = createButton(
      g.metadata.white + " — " + g.metadata.black,
      reportAsyncErrors(() => openGame(g.game_id)),
      "gameLink",
    );
    b.dataset.id = g.game_id;
    const small = document.createElement("small");
    small.textContent = g.demo ? "Демонстрационная" : g.metadata.result;
    b.append(small);
    const del = createButton(
      "×",
      reportAsyncErrors(async () => {
        if (confirm("Удалить эту партию из библиотеки?")) {
          await request("/api/games/" + g.game_id + "?confirmed=true", {
            method: "DELETE",
          });
          await loadGameLibrary(game?.game_id);
        }
      }),
      "delete",
    );
    del.setAttribute("aria-label", "Удалить " + g.metadata.white);
    row.append(b, del);
    list.append(row);
  }
  const selected = games.find((g) => g.game_id === id) || games[0];
  if (selected) await openGame(selected.game_id);
  else {
    ++gameRevision;
    game = null;
    clearBoardChanges();
    void openChat();
    displayedMoves = [];
    elementById("title").textContent = "Добавьте первую партию";
    for (const key of [
      "event",
      "source",
      "counter",
      "pv",
      "stats",
      "variants",
      "status",
      "score",
    ])
      elementById(key).replaceChildren();
    renderGame();
  }
}
function downloadReport(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

elementById("export").onclick = () => {
  if (!game) return;
  downloadReport(
    new Blob(
      [
        JSON.stringify(
          { ...game, mode: selectedAnalysisMode(), moves: displayedMoves },
          null,
          2,
        ),
      ],
      { type: "application/json" },
    ),
    "chess-" + game.game_id + ".json",
  );
};
elementById("exportPgn").onclick = reportAsyncErrors(async () => {
  if (!game) return;
  const { game_id } = game;
  const mode = selectedAnalysisMode();
  const response = await fetch(`/api/games/${game_id}/export.pgn?mode=${mode}`);
  if (!response.ok) {
    const error = await response.json();
    throw Error(error.detail || "Не удалось скачать PGN");
  }
  downloadReport(await response.blob(), `chess-${game_id}.pgn`);
});
// PGN import and board controls

const dialog = elementById<HTMLDialogElement>("dialog");
elementById("import").onclick = () => {
  elementById("importError").textContent = "";
  dialog.showModal();
};
elementById("file").onchange = reportAsyncErrors(async () => {
  const f = elementById<HTMLInputElement>("file").files?.[0];
  if (f) {
    if (f.size > 512000) {
      elementById("importError").textContent = "Файл превышает 512 КБ";
      return;
    }
    elementById<HTMLTextAreaElement>("pgn").value = await f.text();
  }
});
elementById("submit").onclick = async () => {
  try {
    const result = await request<{
      ids: string[];
      errors: { game: number; message: string }[];
    }>("/api/games", {
      method: "POST",
      headers: { "Content-Type": "application/x-chess-pgn" },
      body: elementById<HTMLTextAreaElement>("pgn").value,
    });
    const errors = result.errors
      .map((e) => "Партия " + e.game + " · " + e.message)
      .join("\n");
    if (result.ids.length) {
      dialog.close();
      await loadGameLibrary(result.ids[0]);
      showAnalysisStatus(errors);
      elementById<HTMLTextAreaElement>("pgn").value = "";
      elementById<HTMLInputElement>("file").value = "";
    } else
      elementById("importError").textContent = errors || "Партии не найдены";
  } catch (e) {
    elementById("importError").textContent = String(e);
  }
};
elementById("flip").onclick = () => {
  flipped = !flipped;
  renderGame();
};
elementById("first").onclick = () => navigate(0);
elementById("last").onclick = () => navigate(10000);
elementById("prev").onclick = () =>
  navigate((previewPositions.length ? previewStep : selectedPly) - 1);
elementById("next").onclick = () =>
  navigate((previewPositions.length ? previewStep : selectedPly) + 1);
elementById("back").onclick = () => {
  jumpToGamePly(returnPly ?? selectedPly);
};
document.onkeydown = (e) => {
  if (
    dialog.open ||
    elementById("gameWorkspace").hidden ||
    elementById<HTMLDialogElement>("fenDialog").open ||
    elementById<HTMLDialogElement>("promotion").open ||
    ["INPUT", "TEXTAREA", "SELECT"].includes((e.target as HTMLElement).tagName)
  )
    return;
  const control: Record<string, string> = {
    ArrowLeft: "prev",
    ArrowRight: "next",
    Home: "first",
    End: "last",
  };
  if (control[e.key]) {
    e.preventDefault();
    elementById(control[e.key]).click();
  }
};
elementById("mode").onchange = reportAsyncErrors(async () => {
  if (game) {
    engineBusy = false;
    const n = returnPly ?? selectedPly;
    displayedMoves = game.moves;
    keyMoments = {};
    clearBoardChanges();
    renderHistory();
    navigate(n);
    await refreshAnalysis(++gameRevision);
  }
});
elementById("analyze").onclick = reportAsyncErrors(async () => {
  if (game) {
    const ticket = ++gameRevision;
    await request(
      "/api/games/" + game.game_id + "/analysis?mode=" + selectedAnalysisMode(),
      {
        method: "POST",
      },
    );
    await refreshAnalysis(ticket);
  }
});
// Trainer conversation

type ChatVariant = {
  ply: number;
  fen: string;
  uci: string[];
  label: string;
  start_step?: number;
};
type Turn = {
  verified_threat_chain?: string;
  discussed_move?: {
    ply: number;
    move_number: number;
    color: string;
    san: string;
  };
  variants?: ChatVariant[];
  sources?: { title: string; url: string }[];
  question: string;
  answer: string;
  ply: number;
  fen: string;
  mode?: string;
};
type ChatInput = {
  question: string;
  ply: number;
  fen: string;
  mode: string;
  variation: string[];
};
type ChatEvent = {
  type: string;
  name?: string;
  text?: string;
  message?: string;
  turn?: Turn;
};
declare const markdownit: typeof import("markdown-it");
const markdown = markdownit({ html: false, linkify: false });
markdown.disable("image");
markdown.renderer.rules.link_open = () => "";
markdown.renderer.rules.link_close = () => "";
let chatGameId: string | undefined;
let chatHistory: Turn[] = [];
let streamingTurn: Turn | undefined;
let failedChatInput: ChatInput | undefined;
let chatAbortController: AbortController | undefined;
let chatReady = false;
const questionField = elementById<HTMLTextAreaElement>("question");
const chatSessionHeaders = { "X-Chat-Session": crypto.randomUUID() };

function renderChat() {
  const view = elementById("chatLog");
  view.replaceChildren();
  if (!chatHistory.length && !streamingTurn) {
    const empty = document.createElement("p");
    empty.textContent = trainerConnected
      ? "Спроси меня о любом ходе. Разберём, что произошло на доске."
      : "Подключи Yandex AI Studio для разговора с Роком.";
    view.append(empty);
  }
  for (const turn of streamingTurn
    ? [...chatHistory, streamingTurn]
    : chatHistory) {
    const user = document.createElement("div");
    user.className = "chatUser";
    user.textContent = turn.question;
    const context = document.createElement("small");
    const discussed = turn.discussed_move;
    context.textContent = discussed
      ? "Разбираем · " +
        discussed.move_number +
        (discussed.color === "black" ? "… " : ". ") +
        discussed.san
      : turn.ply
        ? "Доска · полуход " + turn.ply
        : "Доска · начало партии";
    user.append(context);
    const row = document.createElement("div");
    row.className = "chatReply";
    const avatar = document.createElement("img");
    avatar.src = "/coach.svg";
    avatar.alt = "Рок";
    const text = document.createElement("div");
    if (turn.answer) text.innerHTML = markdown.render(turn.answer);
    else if (turn === streamingTurn && chatAbortController) {
      text.className = "waiting";
      text.textContent = "Рок думает";
    } else text.textContent = "Ответ прерван.";
    if (turn.verified_threat_chain) {
      const proof = document.createElement("small");
      proof.className = "chat-verified-threat";
      proof.textContent = turn.verified_threat_chain;
      text.append(proof);
    }
    if (turn.sources?.length) {
      const sources = document.createElement("ul");
      sources.className = "chatSources";
      for (const source of turn.sources) {
        const item = document.createElement("li");
        const link = document.createElement("a");
        link.href = source.url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = source.title;
        item.append(link);
        sources.append(item);
      }
      text.append(sources);
    }
    for (const variant of turn.variants || []) {
      const button = createButton(
        "На доску · " + variant.label,
        reportAsyncErrors(async () => {
          if (!game) return;
          const ticket = ++boardRevision;
          const result = await request<{ positions: string[] }>(
            "/api/variation",
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ fen: variant.fen, moves: variant.uci }),
            },
          );
          if (ticket === boardRevision)
            showVariation(
              variant.ply,
              [variant.fen, ...result.positions],
              variant.uci,
              variant.start_step ?? 1,
            );
        }),
        "chatVariation",
      );
      text.append(button);
    }
    row.append(avatar, text);
    view.append(user, row);
  }
  view.scrollTop = view.scrollHeight;
  refreshCoach();
}
function refreshCoach() {
  elementById("coachState").textContent = chatAbortController
    ? "Думает"
    : engineBusy
      ? "Stockfish анализирует"
      : "Активен";
  elementById("coachMode").textContent = freePosition
    ? "Вернись к партии для чата"
    : trainerConnected
      ? "Yandex AI Studio"
      : "Чат отключён";
  elementById<HTMLButtonElement>("ask").disabled =
    !trainerConnected || !chatReady || !!chatAbortController || !!freePosition;
  if (game) questionField.disabled = !!freePosition;
  elementById<HTMLButtonElement>("clearChat").disabled =
    !chatHistory.length || !!chatAbortController;
  elementById("stopChat").hidden = !chatAbortController;
  elementById("retryChat").hidden = !failedChatInput || !!chatAbortController;
}

async function openChat(id?: string) {
  if (id === chatGameId) return;
  chatAbortController?.abort();
  chatAbortController = undefined;
  chatGameId = id;
  chatHistory = [];
  failedChatInput = undefined;
  streamingTurn = undefined;
  chatReady = false;
  questionField.value = "";
  elementById("chatError").textContent = "";
  renderChat();
  if (!id) return;
  try {
    const data = await request<{ messages: Turn[] }>(
      "/api/games/" + id + "/chat",
      { headers: chatSessionHeaders },
    );
    if (chatGameId === id) {
      chatHistory = data.messages;
      chatReady = true;
      renderChat();
    }
  } catch {
    if (chatGameId === id)
      elementById("chatError").textContent =
        "История недоступна. Открой партию снова.";
  }
}
async function sendChat(input: ChatInput) {
  const id = chatGameId;
  if (
    !id ||
    !trainerConnected ||
    !chatReady ||
    chatAbortController ||
    freePosition
  )
    return;
  const abort = new AbortController();
  chatAbortController = abort;
  failedChatInput = undefined;
  const pending: Turn = { ...input, answer: "" };
  streamingTurn = pending;
  elementById("chatError").textContent = "";
  renderChat();
  try {
    const response = await fetch("/api/games/" + id + "/chat", {
      method: "POST",
      headers: { ...chatSessionHeaders, "Content-Type": "application/json" },
      body: JSON.stringify(input),
      signal: abort.signal,
    });
    if (!response.ok || !response.body) {
      const err = await response.json();
      throw Error(
        typeof err.detail === "string" ? err.detail : "Запрос не выполнен.",
      );
    }
    const reader = response.body
      .pipeThrough(new TextDecoderStream())
      .getReader();
    // A network chunk can end in the middle of a JSON event.
    let buffer = "";
    let complete = false;
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done || chatAbortController !== abort) break;
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          if (!line) continue;
          const event: ChatEvent = JSON.parse(line);
          if (event.type === "error") throw Error(event.message);
          if (event.type === "reset") pending.answer = "";
          if (event.type === "delta") pending.answer += event.text || "";
          if (event.type === "complete" && event.turn) {
            chatHistory.push(event.turn);
            streamingTurn = undefined;
            complete = true;
          }
        }
        renderChat();
      }
    } finally {
      await reader.cancel().catch(() => undefined);
    }
    if (!complete && chatAbortController === abort)
      throw Error("Ответ прерван.");
  } catch (error) {
    if (chatAbortController === abort) {
      failedChatInput = input;
      elementById("chatError").textContent = abort.signal.aborted
        ? "Ответ остановлен."
        : error instanceof Error
          ? error.message
          : "Не удалось получить ответ.";
    }
  } finally {
    if (chatAbortController === abort) {
      chatAbortController = undefined;
      renderChat();
    }
  }
}

elementById("askForm").onsubmit = (e) => {
  e.preventDefault();
  const text = questionField.value.trim();
  if (
    !game ||
    !text ||
    chatAbortController ||
    !trainerConnected ||
    !chatReady ||
    freePosition
  )
    return;
  questionField.value = "";
  void sendChat({
    question: text,
    ply: selectedPly,
    mode: selectedAnalysisMode(),
    fen: currentFen(),
    variation: previewPositions.length
      ? previewMoves.slice(0, previewStep)
      : [],
  });
};
questionField.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    elementById<HTMLFormElement>("askForm").requestSubmit();
  }
};
elementById("stopChat").onclick = () => chatAbortController?.abort();
elementById("retryChat").onclick = () => {
  if (failedChatInput) void sendChat(failedChatInput);
};
elementById("clearChat").onclick = reportAsyncErrors(async () => {
  const id = chatGameId;
  if (!id || !confirm("Очистить переписку по этой партии?")) return;
  await request("/api/games/" + id + "/chat", {
    method: "DELETE",
    headers: chatSessionHeaders,
  });
  if (chatGameId === id) {
    chatHistory = [];
    streamingTurn = undefined;
    failedChatInput = undefined;
    elementById("chatError").textContent = "";
    renderChat();
  }
});
reportAsyncErrors(async () => {
  trainerConnected = (await request<{ connected: boolean }>("/api/trainer"))
    .connected;
  await loadGameLibrary();
})();

type StudyReview = {
  side: "white" | "black";
  level?: "beginner" | "club" | "advanced";
  moments: {
    ply: number;
    move: string;
    reason: string;
    cpl: number | null;
    best: string | null;
    line: string[];
    reply: string[];
    practice: string;
    explanation?: string;
    source: { title: string; url: string } | null;
  }[];
  habits: {
    code: string;
    text: string;
    practice: string;
    plies: number[];
    occurrences?: number;
    games?: number;
  }[];
  player?: string;
  plan?: string[];
  usage?: { prompt_tokens: number; completion_tokens: number };
  elapsed_seconds?: number;
  remembered: { id: string; habit: string; text: string; practice: string }[];
};

function studyText(tag: "p" | "h3" | "h4", text: string) {
  const block = document.createElement(tag);
  block.textContent = text;
  return block;
}

function renderStudyReview(
  view: HTMLElement,
  review: StudyReview,
  url: string,
  refresh: () => void,
) {
  view.replaceChildren();
  view.className = "study-review-layout";
  const timeline = document.createElement("section");
  timeline.className = "study-timeline";
  const sideName = review.side === "black" ? "чёрных" : "белых";
  timeline.append(studyText("h3", `Ошибки ${sideName}`));
  if (!review.moments.length) {
    timeline.append(
      studyText(
        "p",
        `В этом анализе Stockfish не отметил ошибок ${sideName}, требующих разбора.`,
      ),
    );
  }
  const coaching = document.createElement("div");
  coaching.className = "study-coaching";
  view.append(timeline, coaching);

  for (const moment of review.moments) {
    const card = document.createElement("article");
    card.className = "study-moment";
    const header = document.createElement("div");
    header.className = "study-moment-header";
    const goToMove = createButton(moment.move, () => {
      jumpToGamePly(moment.ply);
      elementById("gameBoard").scrollIntoView({ block: "start" });
    });
    goToMove.title = "Показать ход на доске";
    header.append(goToMove, studyText("p", moment.reason));
    if (moment.cpl !== null && moment.cpl > 0) {
      const loss = studyText("p", `−${moment.cpl} cp`);
      loss.className = "study-loss";
      loss.title = "Потеря оценки";
      header.append(loss);
    }
    card.append(header);
    if (moment.explanation) card.append(studyText("p", moment.explanation));
    const evidence = document.createElement(
      moment.explanation ? "details" : "div",
    );
    evidence.className = "study-engine-details";
    if (moment.explanation) {
      const summary = document.createElement("summary");
      summary.textContent = "Показать варианты Stockfish";
      evidence.append(summary);
      if (review.level === "advanced" && evidence instanceof HTMLDetailsElement)
        evidence.open = true;
    }
    if (moment.best) {
      const line = studyText("p", `Выбор Stockfish · ${moment.line.join(" ")}`);
      line.className = "study-engine-line";
      evidence.append(line);
    }
    if (moment.reply.length) {
      const reply = studyText(
        "p",
        `Ответ соперника · ${moment.reply.join(" ")}`,
      );
      reply.className = "study-engine-line";
      evidence.append(reply);
    }
    if (moment.best || moment.reply.length) card.append(evidence);
    card.append(studyText("p", moment.practice));
    if (moment.source) {
      const link = document.createElement("a");
      link.href = moment.source.url;
      link.textContent = moment.source.title;
      link.className = "study-source";
      card.append(link);
    }
    timeline.append(card);
  }

  const practice = document.createElement("section");
  practice.className = "study-notebook";
  practice.append(studyText("h3", "Что повторить"));
  coaching.append(practice);
  if (review.player && review.player !== "?")
    practice.append(studyText("p", `Игрок ${review.player}`));
  if (review.plan?.length) {
    const plan = document.createElement("ol");
    for (const step of review.plan) {
      const item = document.createElement("li");
      item.textContent = step;
      plan.append(item);
    }
    practice.append(plan);
  }
  if (review.usage)
    practice.append(
      studyText(
        "p",
        `Разбор ${review.elapsed_seconds} с · ${review.usage.prompt_tokens} входящих, ${review.usage.completion_tokens} исходящих токенов`,
      ),
    );
  if (!review.habits.length)
    practice.append(
      studyText(
        "p",
        "В этой партии у выбранной стороны нет повторов проверяемых ошибок.",
      ),
    );
  for (const habit of review.habits) {
    const card = document.createElement("article");
    const moves = habit.plies.map(
      (ply) => displayedMoves[ply - 1]?.san ?? String(ply),
    );
    card.append(
      studyText("h4", habit.text),
      studyText(
        "p",
        [
          habit.occurrences === undefined
            ? ""
            : `Случаев ${habit.occurrences}, партий ${habit.games}`,
          moves.length ? `В этой партии ${moves.join(", ")}` : "",
        ]
          .filter(Boolean)
          .join(" · "),
      ),
      studyText("p", habit.practice),
    );
    if (!review.remembered.some((fact) => fact.habit === habit.code)) {
      const action = document.createElement("div");
      const status = studyText("p", "");
      const remember = createButton("Предложить запись в память", async () => {
        remember.disabled = true;
        try {
          const pending = await request<{ id: string }>(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ code: habit.code }),
          });
          const decide = async (accept: boolean) => {
            action
              .querySelectorAll("button")
              .forEach((button) => (button.disabled = true));
            try {
              await request(`/api/study/actions/${pending.id}`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ accept }),
              });
              if (action.isConnected) refresh();
            } catch (error) {
              status.textContent = String(error);
              action
                .querySelectorAll("button")
                .forEach((button) => (button.disabled = false));
            }
          };
          action.replaceChildren(
            studyText("p", `Сохранить «${habit.text}» для следующих партий?`),
            createButton("Сохранить", () => void decide(true)),
            createButton("Отклонить", () => void decide(false)),
            status,
          );
        } catch (error) {
          status.textContent = String(error);
          remember.disabled = false;
        }
      });
      action.append(remember, status);
      card.append(action);
    }
    practice.append(card);
  }

  const memory = document.createElement("section");
  memory.className = "study-notebook";
  memory.append(studyText("h3", "Память об ошибках"));
  coaching.append(memory);
  if (!review.remembered.length) {
    memory.append(
      studyText(
        "p",
        "Здесь появятся ошибки, которые ты сохранишь для следующих партий.",
      ),
    );
  }
  for (const fact of review.remembered) {
    const card = document.createElement("article");
    const status = studyText("p", "");
    status.setAttribute("role", "status");
    const remove = createButton("Удалить", async () => {
      if (!confirm(`Удалить из памяти «${fact.text}»?`)) return;
      remove.disabled = true;
      try {
        await request(
          `/api/study/memory/${encodeURIComponent(fact.id)}?confirmed=true`,
          {
            method: "DELETE",
          },
        );
        if (card.isConnected) refresh();
      } catch (error) {
        status.textContent = String(error);
        remove.disabled = false;
      }
    });
    remove.className = "study-remove";
    remove.setAttribute("aria-label", `Удалить из памяти «${fact.text}»`);
    card.append(
      studyText("h4", fact.text),
      studyText("p", fact.practice),
      remove,
      status,
    );
    memory.append(card);
  }
}

let latestCoachReview: { key: string; result: StudyReview } | undefined;
const studyColor = elementById<HTMLSelectElement>("studyColor");
const studyLevel = elementById<HTMLSelectElement>("studyLevel");
const studyCoachButton = elementById<HTMLButtonElement>("coachStudyReview");

async function loadStudyReview(withCoach = false) {
  if (!game) return;
  if (withCoach && studyCoachButton.disabled) return;
  const color = studyColor.value;
  const level = studyLevel.value;
  const path = `/api/games/${game.game_id}/study-review`;
  const query = `color=${color}&mode=${selectedAnalysisMode()}`;
  const url = `${path}?${query}`;
  const coachUrl = `${path}/coach?${query}&level=${level}`;
  const view = document.createElement("div");
  view.className = "study-review-result-status";
  view.textContent = withCoach
    ? "Рок разбирает ключевые ходы…"
    : "Загружаем учебный разбор…";
  elementById("studyReviewResult").replaceChildren(view);
  if (withCoach) {
    studyCoachButton.disabled = true;
    studyColor.disabled = true;
    studyLevel.disabled = true;
  }
  try {
    const report = withCoach
      ? await request<StudyReview>(coachUrl, { method: "POST" })
      : await request<StudyReview>(url);
    if (!view.isConnected) return;
    if (withCoach) latestCoachReview = { key: coachUrl, result: report };
    if (!withCoach && latestCoachReview?.key === coachUrl) {
      const coached = latestCoachReview.result;
      report.moments = coached.moments;
      report.plan = coached.plan;
      report.usage = coached.usage;
      report.elapsed_seconds = coached.elapsed_seconds;
      report.level = coached.level;
    }
    renderStudyReview(view, report, url, () => void loadStudyReview());
  } catch (error) {
    view.textContent = String(error);
  } finally {
    if (withCoach) {
      studyCoachButton.disabled = false;
      studyColor.disabled = false;
      studyLevel.disabled = false;
    }
  }
}

document.addEventListener("study-memory-changed", () => {
  if (elementById("studyReviewResult").childElementCount)
    void loadStudyReview();
});
studyCoachButton.onclick = () => void loadStudyReview(true);
function changeStudyReviewSettings() {
  const hasExplanation = Boolean(
    elementById("studyReviewResult").querySelector(
      ".study-engine-details summary",
    ),
  );
  void loadStudyReview(hasExplanation);
}
studyColor.onchange = changeStudyReviewSettings;
studyLevel.onchange = changeStudyReviewSettings;

const fenDialog = elementById<HTMLDialogElement>("fenDialog");
const fenForm = elementById<HTMLFormElement>("fenForm");
const fenInput = elementById<HTMLTextAreaElement>("fenInput");
const fenExample = elementById<HTMLButtonElement>("fenExample");
const fenStatus = elementById("fenStatus");
const fenResult = elementById("fenResult");
const exampleFen =
  "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2";

function clearFenResult() {
  fenResult.hidden = true;
  fenStatus.textContent = "";
  fenStatus.removeAttribute("data-error");
  fenInput.removeAttribute("aria-invalid");
}

elementById("openFen").onclick = () => {
  fenDialog.showModal();
  fenInput.focus();
};
fenInput.oninput = clearFenResult;
fenExample.onclick = () => {
  fenInput.value = exampleFen;
  clearFenResult();
  fenInput.focus();
};
fenForm.onsubmit = async (event) => {
  event.preventDefault();
  const board = elementById("fenBoard");
  const lines = elementById("fenLines");
  const submit = fenForm.querySelector<HTMLButtonElement>(
    'button[type="submit"]',
  )!;
  clearFenResult();
  submit.disabled = true;
  fenInput.readOnly = true;
  fenExample.disabled = true;
  lines.replaceChildren();
  fenStatus.textContent = "Stockfish анализирует позицию…";
  try {
    const result = await request<Position & { fen: string; side: string }>(
      "/api/position/analysis",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          fen: fenInput.value,
          mode: selectedAnalysisMode(),
        }),
      },
    );
    board.replaceChildren(
      ...[...pieceLayout(result.fen)].map((piece, index) => {
        const cell = document.createElement("div");
        cell.className = (Math.floor(index / 8) + index) % 2 ? "dark" : "light";
        if (piece !== " ") cell.append(makePiece(piece));
        return cell;
      }),
    );
    fenResult.hidden = false;
    fenStatus.textContent = result.terminal
      ? `Позиция завершена · ${displayScore(result.lines[0]?.white)}`
      : `${result.side === "white" ? "Ход белых" : "Ход чёрных"} · ${displayScore(result.lines[0]?.white)}`;
    for (const line of result.lines.filter(
      (entry) => entry.pv_san.length > 0,
    )) {
      const item = document.createElement("li");
      item.textContent = `${displayScore(line.white)} · ${line.pv_san.slice(0, 6).join(" ")}`;
      lines.append(item);
    }
    elementById("fenVariations").hidden = !lines.childElementCount;
  } catch (error) {
    fenStatus.dataset.error = "true";
    if (error instanceof Error && "status" in error && error.status === 400)
      fenInput.setAttribute("aria-invalid", "true");
    fenStatus.textContent =
      error instanceof Error ? error.message : "Не удалось рассчитать позицию.";
  } finally {
    submit.disabled = false;
    fenInput.readOnly = false;
    fenExample.disabled = false;
  }
};
