type Meta = {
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
type Item = { game_id: string; metadata: Meta; demo: boolean };
type Game = Item & { initial_fen: string; moves: Move[] };
type Status = {
  status: string;
  done?: number;
  total?: number;
  error?: string;
  moves?: Move[];
};
const el = <T extends HTMLElement = HTMLElement>(id: string) =>
  document.getElementById(id) as T;
const btn = (label: string, act: () => void, cls = "") => {
  const b = document.createElement("button");
  b.textContent = label;
  b.className = cls;
  b.onclick = act;
  return b;
};
const mode = () => el<HTMLSelectElement>("mode").value;
let game: Game | null = null,
  rows: Move[] = [],
  ply = 0,
  flipped = false,
  revision = 0,
  trainer = false;
let preview: string[] = [],
  step = 0;
let previewMoves: string[] = [];
let engineBusy = false;
const message = (s: string) => {
  el("status").textContent = s;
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
function guarded(action: () => Promise<void>) {
  return () => {
    action().catch((e) => message(String(e.message)));
  };
}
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
function badge(move?: Move) {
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
function draw(fen: string, last: string, arrow: string, move?: Move) {
  const files = "abcdefgh",
    board = el("board");
  board.replaceChildren();
  const cells = fen
    .split(" ")[0]
    .replace(/[1-8]/g, (n) => " ".repeat(+n))
    .replaceAll("/", "");
  for (let i = 0; i < 64; i++) {
    const j = flipped ? 63 - i : i,
      x = j % 8,
      y = Math.floor(j / 8),
      rank = 8 - y,
      square = files[x] + rank;
    const node = document.createElement("div"),
      p = cells[j];
    node.className =
      "square" +
      ((x + y) % 2 ? " dark" : "") +
      (last.match(/.{2}/g)?.includes(square) ? " last" : "");
    node.dataset.square = square;
    if (p !== " ") node.append(makePiece(p));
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
    const marker = square === last.slice(2, 4) ? badge(move) : undefined;
    if (marker) node.append(marker);
    board.append(node);
  }
  const line = el("arrow").querySelector("line")!;
  line.style.display = arrow ? "" : "none";
  if (arrow) {
    for (let i = 0; i < 2; i++) {
      const x = files.indexOf(arrow[i * 2]),
        y = 8 - Number(arrow[i * 2 + 1]);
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
  if (preview.length) step = Math.max(0, Math.min(preview.length - 1, n));
  else ply = Math.max(0, Math.min(game.moves.length, n));
  render();
}
function render() {
  refreshCoach();
  el("overview").hidden = !rows.some((m) => m.before);
  el("moveCount").textContent = rows.length ? rows.length + " полуходов" : "";
  el("topPlayer").textContent =
    game?.metadata[flipped ? "white" : "black"] || "";
  el("bottomPlayer").textContent =
    game?.metadata[flipped ? "black" : "white"] || "";
  el("topDisc").style.background = flipped ? "#efe4d2" : "#151419";
  el("bottomDisc").style.background = flipped ? "#151419" : "#efe4d2";
  if (!game) {
    el("board").replaceChildren();
    el("history").replaceChildren();
    el("decision").textContent = "";
    el("arrow").querySelector("line")!.style.display = "none";
    el("back").hidden = true;
    el("export").hidden = true;
    el<HTMLButtonElement>("ask").disabled = true;
    el<HTMLInputElement>("question").disabled = true;
    el("balance").style.height = "50%";
    return;
  }
  const move = rows[ply - 1],
    pos = ply ? move?.after : rows[0]?.before,
    line = pos?.lines[0];
  const fen = preview.length
    ? preview[step]
    : move?.fen_after || game.initial_fen;
  draw(
    fen,
    preview.length ? "" : move?.uci || "",
    preview.length ? "" : line?.pv_uci[0] || "",
    preview.length ? undefined : move,
  );
  el("counter").textContent = preview.length
    ? "Вариант " + step + "/" + (preview.length - 1)
    : ply + " / " + rows.length;
  el("back").hidden = !preview.length;
  el("score").textContent = preview.length
    ? "Просмотр варианта"
    : displayScore(line?.white) + " · белые";
  el("decision").textContent =
    move?.before && !preview.length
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
  el("pv").textContent = preview.length
    ? ""
    : line?.pv_san.slice(0, 8).join(" ") || "";
  const score = line?.white;
  el("balance").style.height =
    (score
      ? score.cp === null
        ? score.mate_winning
          ? 100
          : 0
        : 50 + 45 * Math.tanh(score.cp / 350)
      : 50) + "%";
  el("variants").replaceChildren();
  if (!preview.length)
    pos?.lines.forEach((v, index) => {
      if (v.pv_uci.length)
        el("variants").append(
          btn(
            "Вариант " + (index + 1) + " · " + v.pv_san[0],
            guarded(async () => {
              const snapshot = revision,
                from = ply;
              const result = await request<{ positions: string[] }>(
                "/api/variation",
                {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ fen, moves: v.pv_uci.slice(0, 64) }),
                },
              );
              if (snapshot === revision && from === ply) {
                previewMoves = v.pv_uci.slice(0, 64);
                preview = [fen, ...result.positions];
                step = 1;
                render();
              }
            }),
          ),
        );
    });
  const selected = el("history").querySelector(".current");
  selected?.classList.remove("current");
  const current = el("history").querySelector<HTMLElement>(
    '[data-ply="' + ply + '"]',
  );
  current?.classList.add("current");
  if (current) {
    const view = el("history"),
      dy =
        current.getBoundingClientRect().top - view.getBoundingClientRect().top;
    if (dy < 0) view.scrollTop += dy;
    else if (dy + current.offsetHeight > view.clientHeight)
      view.scrollTop += dy + current.offsetHeight - view.clientHeight;
  }
}
function renderHistory() {
  const view = el("history");
  view.replaceChildren();
  let turn: HTMLElement | null = null,
    num = -1;
  for (const m of rows) {
    if (m.move_number !== num) {
      num = m.move_number;
      turn = document.createElement("div");
      turn.className = "turn";
      const label = document.createElement("span");
      label.textContent = num + ".";
      turn.append(label);
      view.append(turn);
    }
    const b = btn(m.san, () => {
      preview = [];
      navigate(m.ply);
    });
    b.style.gridColumn = m.color === "white" ? "2" : "3";
    b.dataset.ply = String(m.ply);
    b.title = m.quality_label || m.classification || m.san;
    const icon = badge(m);
    if (icon) b.append(icon);
    turn!.append(b);
  }
  const stats = el("stats");
  stats.replaceChildren();
  el("export").hidden = !rows.some((m) => m.before);
  if (rows.some((m) => m.before)) {
    const chart = document.createElement("canvas");
    chart.width = 500;
    chart.height = 95;
    chart.style.width = "100%";
    chart.setAttribute(
      "aria-label",
      "Оценка белых по полуходам, шкала от −5 до +5 пешек",
    );
    const ctx = chart.getContext("2d");
    if (ctx) {
      ctx.strokeStyle = "#74857c";
      ctx.beginPath();
      ctx.moveTo(0, 47);
      ctx.lineTo(500, 47);
      ctx.stroke();
      ctx.strokeStyle = "#e9b888";
      ctx.lineWidth = 2;
      ctx.beginPath();
      rows.forEach((m, i) => {
        const s = m.after?.lines[0].white;
        if (!s) return;
        const value = s.cp ?? (s.mate_winning ? 500 : -500),
          x = (i * 499) / Math.max(1, rows.length - 1),
          y = 47 - 45 * Math.max(-1, Math.min(1, value / 500));
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }
    const caption = document.createElement("small");
    caption.textContent = "Оценка белых · от −5 до +5 пешек";
    stats.append(caption, chart);
    for (const c of ["white", "black"]) {
      const ms = rows.filter((m) => m.color === c),
        cp = ms.flatMap((m) => (m.cpl === null ? [] : [m.cpl]));
      const bad = ms.filter((m) =>
        ["Ошибка", "Зевок", "Допущен мат", "Пропущенный мат"].includes(
          m.classification || "",
        ),
      );
      const p = document.createElement("p");
      p.textContent =
        (c === "white" ? "Белые" : "Чёрные") +
        " · ошибок " +
        bad.length +
        " · ср. CPL " +
        (cp.length
          ? Math.round(cp.reduce((a, b) => a + b, 0) / cp.length)
          : "—");
      stats.append(p);
      const moments = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Показать ходы (" + bad.length + ")";
      moments.append(summary);
      if (bad.length) stats.append(moments);
      bad.forEach((m) =>
        moments.append(
          btn(m.move_number + (c === "white" ? ". " : "… ") + m.san, () => {
            preview = [];
            navigate(m.ply);
          }),
        ),
      );
    }
  }
}
async function refreshStatus(ticket: number) {
  if (!game) return;
  const url = "/api/games/" + game.game_id + "/analysis?mode=" + mode();
  const result = await request<Status>(url);
  if (ticket !== revision) return;
  engineBusy = result.status === "running";
  render();
  message(
    result.status === "running"
      ? "Stockfish · " + result.done + " / " + result.total
      : result.status === "complete"
        ? "Анализ сохранён"
        : result.error || "",
  );
  if (result.moves) {
    rows = result.moves;
    renderHistory();
    render();
  }
  if (result.status === "running")
    setTimeout(() => {
      if (ticket === revision) guarded(() => refreshStatus(ticket))();
    }, 550);
}
async function openGame(id: string) {
  const ticket = ++revision;
  const next = await request<Game>("/api/games/" + id);
  if (ticket !== revision) return;
  engineBusy = false;
  game = next;
  void openChat(id);
  rows = game.moves;
  ply = 0;
  preview = [];
  message("");
  document
    .querySelectorAll(".gameLink")
    .forEach((b) =>
      b.classList.toggle("selected", (b as HTMLElement).dataset.id === id),
    );
  el("title").textContent = game.metadata.white + " — " + game.metadata.black;
  el("event").textContent =
    (game.demo ? "Демонстрационная партия · " : "") +
    (game.metadata.event || "Партия");
  el("source").textContent = game.metadata.source || "";
  renderHistory();
  navigate(0);
  await refreshStatus(ticket);
}
async function library(id?: string) {
  const games = await request<Item[]>("/api/games");
  const list = el("library");
  list.replaceChildren();
  el("gameCount").textContent = String(games.length);
  for (const g of games) {
    const row = document.createElement("div");
    row.className = "libraryRow";
    const b = btn(
      g.metadata.white + " — " + g.metadata.black,
      guarded(() => openGame(g.game_id)),
      "gameLink",
    );
    b.dataset.id = g.game_id;
    const small = document.createElement("small");
    small.textContent = g.demo ? "Демонстрационная" : g.metadata.result;
    b.append(small);
    const del = btn(
      "×",
      guarded(async () => {
        if (confirm("Удалить эту партию из библиотеки?")) {
          await request("/api/games/" + g.game_id, { method: "DELETE" });
          await library(game?.game_id);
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
    ++revision;
    game = null;
    void openChat();
    rows = [];
    el("title").textContent = "Добавьте первую партию";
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
      el(key).replaceChildren();
    render();
  }
}
el("export").onclick = () => {
  if (!game) return;
  const url = URL.createObjectURL(
    new Blob(
      [JSON.stringify({ ...game, mode: mode(), moves: rows }, null, 2)],
      { type: "application/json" },
    ),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = "chess-" + game.game_id + ".json";
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
};
const dialog = el<HTMLDialogElement>("dialog");
el("import").onclick = () => {
  el("importError").textContent = "";
  dialog.showModal();
};
el("file").onchange = guarded(async () => {
  const f = el<HTMLInputElement>("file").files?.[0];
  if (f) {
    if (f.size > 512000) {
      el("importError").textContent = "Файл превышает 512 КБ";
      return;
    }
    el<HTMLTextAreaElement>("pgn").value = await f.text();
  }
});
el("submit").onclick = async () => {
  try {
    const result = await request<{
      ids: string[];
      errors: { game: number; message: string }[];
    }>("/api/games", {
      method: "POST",
      headers: { "Content-Type": "application/x-chess-pgn" },
      body: el<HTMLTextAreaElement>("pgn").value,
    });
    const errors = result.errors
      .map((e) => "Партия " + e.game + " · " + e.message)
      .join("\n");
    if (result.ids.length) {
      dialog.close();
      await library(result.ids[0]);
      message(errors);
      el<HTMLTextAreaElement>("pgn").value = "";
      el<HTMLInputElement>("file").value = "";
    } else el("importError").textContent = errors || "Партии не найдены";
  } catch (e) {
    el("importError").textContent = String(e);
  }
};
el("flip").onclick = () => {
  flipped = !flipped;
  render();
};
el("first").onclick = () => navigate(0);
el("last").onclick = () => navigate(10000);
el("prev").onclick = () => navigate((preview.length ? step : ply) - 1);
el("next").onclick = () => navigate((preview.length ? step : ply) + 1);
el("back").onclick = () => {
  preview = [];
  render();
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
    el(control[e.key]).click();
  }
};
el("mode").onchange = guarded(async () => {
  if (game) {
    engineBusy = false;
    const n = ply;
    rows = game.moves;
    preview = [];
    renderHistory();
    navigate(n);
    await refreshStatus(++revision);
  }
});
el("analyze").onclick = guarded(async () => {
  if (game) {
    const ticket = ++revision;
    await request("/api/games/" + game.game_id + "/analysis?mode=" + mode(), {
      method: "POST",
    });
    await refreshStatus(ticket);
  }
});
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
let chatGame: string | undefined,
  chat: Turn[] = [],
  draft: Turn | undefined;
let failed: ChatInput | undefined, controller: AbortController | undefined;
let chatReady = false;
const question = el<HTMLTextAreaElement>("question");

function renderChat() {
  const view = el("chatLog");
  view.replaceChildren();
  if (!chat.length && !draft) {
    const empty = document.createElement("p");
    empty.textContent = trainer
      ? "Спроси меня о любом ходе. Разберём, что произошло на доске."
      : "Подключи Yandex AI Studio для разговора с Роком.";
    view.append(empty);
  }
  for (const turn of draft ? [...chat, draft] : chat) {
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
    else if (turn === draft && controller) {
      text.className = "waiting";
      text.textContent = "Рок думает";
    } else text.textContent = "Ответ прерван.";
    for (const variant of turn.variants || []) {
      const button = btn(
        "На доску · " + variant.label,
        guarded(async () => {
          const id = chatGame;
          const result = await request<{ positions: string[] }>(
            "/api/variation",
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ fen: variant.fen, moves: variant.uci }),
            },
          );
          if (id === chatGame) {
            ply = variant.ply;
            preview = [variant.fen, ...result.positions];
            previewMoves = variant.uci;
            step = 1;
            render();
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
  el("coachState").textContent = controller
    ? "Думает"
    : engineBusy
      ? "Stockfish анализирует"
      : "На связи";
  el("coachMode").textContent = trainer ? "Yandex AI Studio" : "Чат отключён";
  el<HTMLButtonElement>("ask").disabled =
    !trainer || !chatReady || !!controller;
  el<HTMLButtonElement>("clearChat").disabled = !chat.length || !!controller;
  el("stopChat").hidden = !controller;
  el("retryChat").hidden = !failed || !!controller;
}

async function openChat(id?: string) {
  if (id === chatGame) return;
  controller?.abort();
  controller = undefined;
  chatGame = id;
  chat = [];
  failed = undefined;
  draft = undefined;
  chatReady = false;
  question.value = "";
  el("chatError").textContent = "";
  renderChat();
  if (!id) return;
  try {
    const data = await request<{ messages: Turn[] }>(
      "/api/games/" + id + "/chat",
    );
    if (chatGame === id) {
      chat = data.messages;
      chatReady = true;
      renderChat();
    }
  } catch {
    if (chatGame === id)
      el("chatError").textContent = "История недоступна. Открой партию снова.";
  }
}
async function sendChat(input: ChatInput) {
  const id = chatGame;
  if (!id || !trainer || !chatReady || controller) return;
  const abort = new AbortController();
  controller = abort;
  failed = undefined;
  const pending: Turn = { ...input, answer: "" };
  draft = pending;
  el("chatError").textContent = "";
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
    let buffer = "",
      complete = false;
    try {
      for (;;) {
        const { value, done } = await reader.read();
        if (done || controller !== abort) break;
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
            chat.push(event.turn);
            draft = undefined;
            complete = true;
          }
        }
        renderChat();
      }
    } finally {
      await reader.cancel().catch(() => undefined);
    }
    if (!complete && controller === abort) throw Error("Ответ прерван.");
  } catch (error) {
    if (controller === abort) {
      failed = input;
      el("chatError").textContent = abort.signal.aborted
        ? "Ответ остановлен."
        : error instanceof Error
          ? error.message
          : "Не удалось получить ответ.";
    }
  } finally {
    if (controller === abort) {
      controller = undefined;
      renderChat();
    }
  }
}

el("askForm").onsubmit = (e) => {
  e.preventDefault();
  const text = question.value.trim();
  if (!game || !text || controller || !trainer || !chatReady) return;
  question.value = "";
  void sendChat({
    question: text,
    ply,
    mode: mode(),
    fen: preview.length
      ? preview[step]
      : rows[ply - 1]?.fen_after || game.initial_fen,
    variation: preview.length ? previewMoves.slice(0, step) : [],
  });
};
question.onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    el<HTMLFormElement>("askForm").requestSubmit();
  }
};
el("stopChat").onclick = () => controller?.abort();
el("retryChat").onclick = () => {
  if (failed) void sendChat(failed);
};
el("clearChat").onclick = guarded(async () => {
  const id = chatGame;
  if (!id || !confirm("Очистить переписку по этой партии?")) return;
  await request("/api/games/" + id + "/chat", { method: "DELETE" });
  if (chatGame === id) {
    chat = [];
    draft = undefined;
    failed = undefined;
    el("chatError").textContent = "";
    renderChat();
  }
});
guarded(async () => {
  trainer = (await request<{ connected: boolean }>("/api/trainer")).connected;
  await library();
})();
