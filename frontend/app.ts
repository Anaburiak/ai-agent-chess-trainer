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
const pieces: Record<string, string> = {
  k: "♚",
  q: "♛",
  r: "♜",
  b: "♝",
  n: "♞",
  p: "♟",
};
function draw(fen: string, last: string, arrow: string) {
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
    if (p !== " ") {
      const piece = document.createElement("span");
      piece.textContent = pieces[p.toLowerCase()];
      piece.className = p === p.toUpperCase() ? "whitePiece" : "";
      node.append(piece);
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
  clearCoach();
  render();
}
function render() {
  refreshCoach();
  el("overview").hidden = !rows.some((m) => m.before);
  el("moveCount").textContent = rows.length ? rows.length + " полуходов" : "";
  el("prompts")
    .querySelectorAll<HTMLButtonElement>("button")
    .forEach((b) => (b.disabled = !game || !!preview.length || engineBusy));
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
          move.classification,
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
                clearCoach();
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
  el<HTMLButtonElement>("ask").disabled = !!preview.length || engineBusy;
  el<HTMLInputElement>("question").disabled =
    el<HTMLButtonElement>("ask").disabled;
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
    const b = btn(m.san + (m.cpl !== null && m.cpl > 50 ? " ?" : ""), () => {
      preview = [];
      navigate(m.ply);
    });
    b.style.gridColumn = m.color === "white" ? "2" : "3";
    b.dataset.ply = String(m.ply);
    b.title = m.classification || m.san;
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
type Prompt = "decision" | "line" | "exercise" | "free";
let coachTicket = 0;
let engineBusy = false;
let exerciseLine: Line | undefined;
let coachReply: { state: string; text: string } | undefined;

function clearCoach() {
  coachTicket++;
  coachReply = undefined;
  exerciseLine = undefined;
  el<HTMLInputElement>("question").value = "";
}

function showCoach(state: string, text: string) {
  el("coachState").textContent = state;
  el("lesson").textContent = text;
}

function refreshCoach() {
  document.body.classList.toggle(
    "exercise",
    !!exerciseLine && !!game && !preview.length,
  );
  const move = rows[ply - 1];
  el("coachMode").textContent = trainer ? "Учебный агент" : "Локальный разбор";
  if (!game)
    return showCoach(
      "На связи",
      "Я Рок. Добавь партию — посмотрим, где игра свернула.",
    );
  if (preview.length)
    return showCoach(
      "Разбирает вариант",
      "Листай линию стрелками. Вернёшься к партии — обсудим сыгранный ход.",
    );
  if (engineBusy)
    return showCoach(
      "Анализирует",
      "Stockfish считает варианты. Пока он занят, можно листать партию.",
    );
  if (coachReply) return showCoach(coachReply.state, coachReply.text);
  if (!move)
    return showCoach(
      "На связи",
      "Я Рок. Выбери ход в записи — посмотрим, что он дал и чем пришлось заплатить.",
    );
  if (!move.before)
    return showCoach(
      "На связи",
      "Вижу " +
        move.san +
        ". Запусти анализ, и сверим идею с ответом соперника.",
    );
  const issue = [
    "Неточность",
    "Ошибка",
    "Зевок",
    "Пропущенный мат",
    "Допущен мат",
  ].includes(move.classification || "");
  showCoach(issue ? "Заметил ошибку" : "Даёт совет", decisionText(move));
}

function decisionText(move: Move) {
  const best = move.before?.lines[0]?.pv_san[0];
  const compare =
    best && best !== move.san
      ? " Вместо этого движок выбирает " + best + "."
      : "";
  if (move.after?.terminal === "CHECKMATE")
    return move.san + " — мат. У соперника закончились ответы.";
  if (move.classification === "Пропущенный мат")
    return move.san + " выпускает форсированный мат." + compare;
  if (move.classification === "Допущен мат")
    return (
      "После " + move.san + " у соперника есть форсированный мат." + compare
    );
  if (move.cpl !== null && move.cpl > 20)
    return (
      move.san +
      " — " +
      move.classification?.toLowerCase() +
      ". Цена хода по оценке движка — " +
      (move.cpl / 100).toFixed(2).replace(".", ",") +
      " пешки." +
      compare
    );
  if (best === move.san)
    return (
      move.san +
      " — первый выбор Stockfish. Теперь смотри за соперника: какой ответ проверит этот ход?"
    );
  return (
    move.san + " · " + (move.classification || "Ход партии") + "." + compare
  );
}

async function askCoach(prompt: Prompt, question: string) {
  if (!game || !question.trim()) return;
  const ticket = ++coachTicket;
  const move = rows[ply - 1],
    pos = ply ? move?.after : rows[0]?.before;
  const line = pos?.lines[0];
  const reply = (state: string, text: string) => {
    if (ticket !== coachTicket) return;
    coachReply = { state, text };
    refreshCoach();
  };
  if (preview.length || engineBusy) {
    refreshCoach();
    return;
  }
  if (trainer && move?.before && prompt !== "exercise" && !exerciseLine) {
    coachReply = {
      state: "Думает",
      text: "Сверяю твой вопрос с этой позицией…",
    };
    refreshCoach();
    try {
      const result = await request<{
        connected: boolean;
        lesson?: {
          explanation: string;
          recommendations: string[];
          sources: string[];
          exercise?: { question: string };
        };
      }>("/api/games/" + game.game_id + "/trainer/" + ply + "?mode=" + mode(), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (result.lesson) {
        const lesson = result.lesson;
        reply(
          lesson.exercise ? "Предлагает упражнение" : "Даёт совет",
          [
            lesson.explanation,
            ...lesson.recommendations,
            ...lesson.sources,
            lesson.exercise?.question,
          ]
            .filter(Boolean)
            .join("\n"),
        );
      } else
        reply(
          "На связи",
          "Учебный агент отключился. Открой партию заново для локального разбора.",
        );
    } catch {
      reply(
        "Связь прервалась",
        "Ответ не дошёл. Вопрос остался в поле — попробуй ещё раз.",
      );
    }
    return;
  }
  if (exerciseLine && prompt === "free") {
    const input = question.trim().replace(/[+#]$/, "");
    const correct = [
      exerciseLine.pv_san[0].replace(/[+#]$/, ""),
      exerciseLine.pv_uci[0],
    ].includes(input);
    if (correct) {
      exerciseLine = undefined;
      reply(
        "Даёт совет",
        "Точно. Это первая линия Stockfish. Теперь посмотри, чем отвечает соперник.",
      );
    } else
      reply(
        "Предлагает упражнение",
        "Ищу первый ход сохранённой линии. Попробуй ещё раз в SAN или UCI. Кнопка «Лучший вариант» откроет ответ.",
      );
    return;
  }
  exerciseLine = undefined;
  if (prompt === "free" && /вместо|следовало|нужно было/i.test(question))
    prompt = "decision";
  if (prompt === "free") {
    if (/упражнен|задач/i.test(question)) prompt = "exercise";
    else if (/вместо|лучши|вариант|идея/i.test(question)) prompt = "line";
    else if (/ошиб|зевок|оцени|объясни/i.test(question)) prompt = "decision";
    else {
      reply(
        "На связи",
        "В локальном режиме я разберу ход, покажу линию или дам задачу. Выбери тему под ответом.",
      );
      return;
    }
  }
  if (!pos) {
    reply(
      "Ждёт анализа",
      "Сначала нажми «Анализировать». Тогда у нас будут оценки и варианты для этой позиции.",
    );
    return;
  }
  if (prompt === "decision") {
    reply(
      "Разбор хода",
      move
        ? decisionText(move)
        : "Мы на старте. Выбери ход в записи — покажу его оценку.",
    );
    return;
  }
  if (!line?.pv_san.length) {
    reply(
      "Разбор позиции",
      pos.terminal
        ? "Партия здесь закончилась. Вернись на ход назад и попробуй найти продолжение."
        : "У движка нет линии для этой позиции.",
    );
    return;
  }
  if (prompt === "exercise") {
    exerciseLine = line;
    reply(
      "Предлагает упражнение",
      "Твой ход. Как бы ты сыграл " +
        ((ply ? move.fen_after : game.initial_fen).split(" ")[1] === "w"
          ? "белыми"
          : "чёрными") +
        "? Введи первый ход линии в SAN или UCI.",
    );
  } else
    reply(
      "Даёт совет",
      "Из позиции на доске начни с " +
        line.pv_san[0] +
        ". " +
        (line.pv_san.length > 1
          ? "Проверь продолжение: " + line.pv_san.slice(0, 6).join(" ") + "."
          : "Это первый выбор движка."),
    );
}

const questions: Record<string, string> = {
  decision: "Как оценить сыгранный ход?",
  line: "Какой лучший вариант из позиции на доске?",
  exercise: "Дай упражнение по этой позиции.",
};
el("prompts")
  .querySelectorAll<HTMLButtonElement>("button")
  .forEach((button) => {
    button.onclick = () => {
      const key = button.dataset.prompt!;
      el<HTMLInputElement>("question").value = "";
      void askCoach(key as Prompt, questions[key]);
    };
  });
el("askForm").onsubmit = (e) => {
  e.preventDefault();
  void askCoach("free", el<HTMLInputElement>("question").value);
};
guarded(async () => {
  trainer = (await request<{ connected: boolean }>("/api/trainer")).connected;
  await library();
})();
