// API responses

type GameMetadata = {
  white: string;
  black: string;
  event: string;
  source: string;
  result: string;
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
};
type GameSummary = { game_id: string; metadata: GameMetadata; demo: boolean };
type Game = GameSummary & { initial_fen: string; moves: Move[] };
type AnalysisStatus = {
  status: string;
  done?: number;
  total?: number;
  error?: string;
  moves?: Move[];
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
let selectedPly = 0;
let flipped = false;
let gameRevision = 0;
let trainerConnected = false;
let engineBusy = false;

let previewPositions: string[] = [];
let previewMoves: string[] = [];
let previewStep = 0;

const showAnalysisStatus = (text: string) => {
  elementById("status").textContent = text;
};
async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok)
    throw Error(
      typeof data.detail === "string" ? data.detail : "Ошибка запроса",
    );
  return data;
}
function reportAsyncErrors(action: () => Promise<void>) {
  return () => {
    action().catch((e) => showAnalysisStatus(String(e.message)));
  };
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
  const cells = fen
    .split(" ")[0]
    .replace(/[1-8]/g, (n) => " ".repeat(+n))
    .replaceAll("/", "");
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
  const line = elementById("arrow").querySelector("line")!;
  line.style.display = bestMoveUci ? "" : "none";
  if (bestMoveUci) {
    for (let i = 0; i < 2; i++) {
      const x = files.indexOf(bestMoveUci[i * 2]),
        y = 8 - Number(bestMoveUci[i * 2 + 1]);
      line.setAttribute("x" + (i + 1), String(0.5 + (flipped ? 7 - x : x)));
      line.setAttribute("y" + (i + 1), String(0.5 + (flipped ? 7 - y : y)));
    }
  }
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
function navigate(n: number) {
  if (!game) return;
  if (previewPositions.length)
    previewStep = Math.max(0, Math.min(previewPositions.length - 1, n));
  else selectedPly = Math.max(0, Math.min(game.moves.length, n));
  renderGame();
}
function renderGame() {
  refreshCoach();
  elementById("overview").hidden = !displayedMoves.some((m) => m.before);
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
    elementById("decision").textContent = "";
    elementById("arrow").querySelector("line")!.style.display = "none";
    elementById("back").hidden = true;
    elementById("export").hidden = true;
    elementById<HTMLButtonElement>("ask").disabled = true;
    elementById<HTMLInputElement>("question").disabled = true;
    elementById("balance").style.height = "50%";
    return;
  }
  const move = displayedMoves[selectedPly - 1];
  const positionAnalysis = selectedPly
    ? move?.after
    : displayedMoves[0]?.before;
  const bestLine = positionAnalysis?.lines[0];
  const fen = previewPositions.length
    ? previewPositions[previewStep]
    : move?.fen_after || game.initial_fen;
  drawBoard(
    fen,
    previewPositions.length ? "" : move?.uci || "",
    previewPositions.length ? "" : bestLine?.pv_uci[0] || "",
    previewPositions.length ? undefined : move,
  );
  elementById("counter").textContent = previewPositions.length
    ? "Вариант " + previewStep + "/" + (previewPositions.length - 1)
    : selectedPly + " / " + displayedMoves.length;
  elementById("back").hidden = !previewPositions.length;
  elementById("score").textContent = previewPositions.length
    ? "Просмотр варианта"
    : displayScore(bestLine?.white) + " · белые";
  elementById("decision").textContent =
    move?.before && !previewPositions.length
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
  elementById("pv").textContent = previewPositions.length
    ? ""
    : bestLine?.pv_san.slice(0, 8).join(" ") || "";
  const score = bestLine?.white;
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
  if (!previewPositions.length)
    positionAnalysis?.lines.forEach((variant, index) => {
      if (variant.pv_uci.length)
        elementById("variants").append(
          createButton(
            "Вариант " + (index + 1) + " · " + variant.pv_san[0],
            reportAsyncErrors(async () => {
              const snapshot = gameRevision,
                from = selectedPly;
              const result = await request<{ positions: string[] }>(
                "/api/variation",
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    fen,
                    moves: variant.pv_uci.slice(0, 64),
                  }),
                },
              );
              if (snapshot === gameRevision && from === selectedPly) {
                previewMoves = variant.pv_uci.slice(0, 64);
                previewPositions = [fen, ...result.positions];
                previewStep = 1;
                renderGame();
              }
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
    const moveButton = createButton(move.san, () => {
      previewPositions = [];
      navigate(move.ply);
    });
    moveButton.style.gridColumn = move.color === "white" ? "2" : "3";
    moveButton.dataset.ply = String(move.ply);
    moveButton.title = move.quality_label || move.classification || move.san;
    const icon = createQualityBadge(move);
    if (icon) moveButton.append(icon);
    turn!.append(moveButton);
  }

  const stats = elementById("stats");
  stats.replaceChildren();
  const hasAnalysis = displayedMoves.some((move) => move.before);
  elementById("export").hidden = !hasAnalysis;
  if (hasAnalysis) {
    const chart = document.createElement("canvas");
    chart.width = 500;
    chart.height = 95;
    chart.style.width = "100%";
    chart.setAttribute(
      "aria-label",
      "Оценка белых по полуходам, шкала от −5 до +5 пешек",
    );
    const canvasContext = chart.getContext("2d");
    if (canvasContext) {
      canvasContext.strokeStyle = "#74857c";
      canvasContext.beginPath();
      canvasContext.moveTo(0, 47);
      canvasContext.lineTo(500, 47);
      canvasContext.stroke();
      canvasContext.strokeStyle = "#e9b888";
      canvasContext.lineWidth = 2;
      canvasContext.beginPath();
      displayedMoves.forEach((move, index) => {
        const score = move.after?.lines[0].white;
        if (!score) return;
        const value = score.cp ?? (score.mate_winning ? 500 : -500),
          x = (index * 499) / Math.max(1, displayedMoves.length - 1),
          y = 47 - 45 * Math.max(-1, Math.min(1, value / 500));
        if (index === 0) canvasContext.moveTo(x, y);
        else canvasContext.lineTo(x, y);
      });
      canvasContext.stroke();
    }
    const caption = document.createElement("small");
    caption.textContent = "Оценка белых · от −5 до +5 пешек";
    stats.append(caption, chart);
    for (const color of ["white", "black"]) {
      const sideMoves = displayedMoves.filter((move) => move.color === color);
      const losses = sideMoves.flatMap((move) =>
        move.cpl === null ? [] : [move.cpl],
      );
      const criticalMoves = sideMoves.filter((move) =>
        ["Ошибка", "Зевок", "Допущен мат", "Пропущенный мат"].includes(
          move.classification || "",
        ),
      );
      const summaryText = document.createElement("p");
      summaryText.textContent =
        (color === "white" ? "Белые" : "Чёрные") +
        " · ошибок " +
        criticalMoves.length +
        " · ср. CPL " +
        (losses.length
          ? Math.round(
              losses.reduce((total, loss) => total + loss, 0) / losses.length,
            )
          : "—");
      stats.append(summaryText);
      const moments = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Показать ходы (" + criticalMoves.length + ")";
      moments.append(summary);
      if (criticalMoves.length) stats.append(moments);
      criticalMoves.forEach((move) =>
        moments.append(
          createButton(
            move.move_number + (color === "white" ? ". " : "… ") + move.san,
            () => {
              previewPositions = [];
              navigate(move.ply);
            },
          ),
        ),
      );
    }
  }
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
  selectedPly = 0;
  previewPositions = [];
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
  elementById("source").textContent = game.metadata.source || "";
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
          await request("/api/games/" + g.game_id, { method: "DELETE" });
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
elementById("export").onclick = () => {
  if (!game) return;
  const url = URL.createObjectURL(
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
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "chess-" + game.game_id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};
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
  previewPositions = [];
  renderGame();
};
document.onkeydown = (e) => {
  if (
    dialog.open ||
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
    const n = selectedPly;
    displayedMoves = game.moves;
    previewPositions = [];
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

type ChatVariant = { ply: number; fen: string; uci: string[]; label: string };
type Turn = {
  variants?: ChatVariant[];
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
let chatGameId: string | undefined;
let chatHistory: Turn[] = [];
let streamingTurn: Turn | undefined;
let failedChatInput: ChatInput | undefined;
let chatAbortController: AbortController | undefined;
let chatReady = false;
const questionField = elementById<HTMLTextAreaElement>("question");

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
    context.textContent = "Позиция · " + turn.ply + " полуход";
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
    for (const variant of turn.variants || []) {
      const button = createButton(
        "На доску · " + variant.label,
        reportAsyncErrors(async () => {
          const id = chatGameId;
          const result = await request<{ positions: string[] }>(
            "/api/variation",
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ fen: variant.fen, moves: variant.uci }),
            },
          );
          if (id === chatGameId) {
            selectedPly = variant.ply;
            previewPositions = [variant.fen, ...result.positions];
            previewMoves = variant.uci;
            previewStep = 1;
            renderGame();
          }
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
      : "На связи";
  elementById("coachMode").textContent = trainerConnected
    ? "Yandex AI Studio"
    : "Чат отключён";
  elementById<HTMLButtonElement>("ask").disabled =
    !trainerConnected || !chatReady || !!chatAbortController;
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
  if (!id || !trainerConnected || !chatReady || chatAbortController) return;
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
      headers: { "Content-Type": "application/json" },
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
  if (!game || !text || chatAbortController || !trainerConnected || !chatReady)
    return;
  questionField.value = "";
  void sendChat({
    question: text,
    ply: selectedPly,
    mode: selectedAnalysisMode(),
    fen: previewPositions.length
      ? previewPositions[previewStep]
      : displayedMoves[selectedPly - 1]?.fen_after || game.initial_fen,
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
  await request("/api/games/" + id + "/chat", { method: "DELETE" });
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
