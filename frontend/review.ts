type Score = {
  cp: number | null;
  mate: number | null;
  mate_winning: boolean | null;
};
type Analysis = { lines: { white: Score }[] };
type ReviewMove = {
  ply: number;
  move_number: number;
  color: string;
  san: string;
  cpl: number | null;
  quality?: string;
  before?: Analysis;
  after?: Analysis;
};
type Names = { white: string; black: string };
type Point = { ply: number; label: string; score: Score };
export type KeyMoments = Record<number, string[]>;

const categories = [
  ["brilliant", "Блестящий"],
  ["great", "Отличный"],
  ["best", "Лучший"],
  ["excellent", "Превосходный"],
  ["good", "Хороший"],
  ["book", "Теоретический"],
  ["inaccuracy", "Неточность"],
  ["mistake", "Ошибка"],
  ["miss", "Упущенная возможность"],
  ["blunder", "Зевок"],
] as const;

const svgNS = "http://www.w3.org/2000/svg";
function element<K extends keyof HTMLElementTagNameMap>(
  tag: K,
  text = "",
  className = "",
) {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = className;
  return node;
}

function svg(tag: string, attrs: Record<string, string | number> = {}) {
  const node = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attrs))
    node.setAttribute(key, String(value));
  return node;
}

function moveLabel(move: ReviewMove) {
  return move.move_number + (move.color === "black" ? "… " : ". ") + move.san;
}

function formatScore(score: Score) {
  if (score.cp !== null)
    return (score.cp > 0 ? "+" : "") + (score.cp / 100).toFixed(2);
  const side = score.mate_winning ? "Белые" : "Чёрные";
  return (
    side +
    " · " +
    (score.mate ? "мат в " + Math.abs(score.mate) : "мат на доске")
  );
}

function qualityBadge(quality: string) {
  const icon = svg("svg", {
    class: "quality",
    viewBox: "0 0 24 24",
    "aria-hidden": "true",
  });
  icon.append(svg("use", { href: "/quality.svg#" + quality }));
  return icon;
}

function comparison(moves: ReviewMove[], names: Names) {
  const white = moves.filter((move) => move.color === "white");
  const black = moves.filter((move) => move.color === "black");
  const players = [white, black];
  const table = element("table", "", "review-comparison");
  table.setAttribute("aria-label", "Сравнение игры белых и чёрных");
  const header = table.createTHead().insertRow();
  for (const [text, label] of [
    [names.white, "Белые"],
    ["Показатель", ""],
    [names.black, "Чёрные"],
  ]) {
    const cell = element("th", text);
    cell.scope = "col";
    if (label) cell.append(element("small", label));
    header.append(cell);
  }

  const body = table.createTBody();
  function addRow(
    label: string,
    values: (number | string)[],
    quality?: string,
  ) {
    const row = body.insertRow();
    row.insertCell().textContent = String(values[0]);
    const caption = element("th");
    caption.scope = "row";
    if (quality) caption.append(qualityBadge(quality));
    caption.append(document.createTextNode(label));
    row.append(caption);
    row.insertCell().textContent = String(values[1]);
  }

  const analyzed = players.map((player) =>
    player.filter((move) => move.before && move.after),
  );
  addRow(
    "Сыграно ходов",
    players.map((player) => player.length),
  );
  addRow(
    "Проанализировано",
    analyzed.map((player) => player.length || "—"),
  );
  addRow(
    "Средняя потеря · ACPL",
    analyzed.map((player) => {
      const losses = player.flatMap((move) =>
        move.cpl === null ? [] : [move.cpl],
      );
      return losses.length
        ? (losses.reduce((sum, loss) => sum + loss, 0) / losses.length).toFixed(
            1,
          ) + " cp"
        : "—";
    }),
  );
  for (const [quality, label] of categories) {
    addRow(
      label,
      analyzed.map((player) => {
        const classified = player.filter((move) => move.quality);
        return classified.length
          ? classified.filter((move) => move.quality === quality).length
          : "—";
      }),
      quality,
    );
  }
  return table;
}

function renderChart(
  points: Point[],
  moments: KeyMoments,
  lastPly: number,
  jump: (ply: number) => void,
  chartWidth: number,
) {
  const frame = element("div", "", "review-chart-frame");
  frame.append(element("h3", "Оценка позиции"));
  const caption = element("output", "", "review-chart-value");
  caption.id = "reviewChartValue";
  frame.append(caption);
  const chart = svg("svg", {
    viewBox: `0 0 ${chartWidth} 300`,
    class: "review-chart",
    role: "img",
    "aria-label": "График оценки Stockfish с точки зрения белых",
  });
  const compact = chartWidth < 450;
  const plotLeft = compact ? 48 : 68;
  const plotRight = chartWidth - 14;
  const zeroLineY = 135;
  const scoreHalfHeight = 91;
  const whiteMateY = 24;
  const blackMateY = 246;
  const plotWidth = plotRight - plotLeft;
  const plyToX = (ply: number) =>
    plotLeft + (plotWidth * ply) / Math.max(1, lastPly);
  const magnitude = Math.max(
    200,
    ...points.map((point) => Math.abs(point.score.cp ?? 0)),
  );
  const unit = 100 * Math.max(1, Math.ceil(magnitude / 400));
  const limit = 2 * unit * Math.ceil(magnitude / (2 * unit));
  const scoreToY = (score: Score) => {
    if (score.cp === null) {
      return score.mate_winning ? whiteMateY : blackMateY;
    }
    return zeroLineY - (scoreHalfHeight * score.cp) / limit;
  };
  chart.append(
    svg("rect", {
      x: plotLeft,
      y: 17,
      width: plotWidth,
      height: zeroLineY - 17,
      class: "review-white-field",
    }),
    svg("rect", {
      x: plotLeft,
      y: zeroLineY,
      width: plotWidth,
      height: 254 - zeroLineY,
      class: "review-black-field",
    }),
  );
  function tick(label: string, at: number) {
    const text = svg("text", {
      x: plotLeft - 9,
      y: at + 4,
      "text-anchor": "end",
    });
    text.textContent = label;
    chart.append(
      svg("line", {
        x1: plotLeft,
        x2: plotRight,
        y1: at,
        y2: at,
        class: at === zeroLineY ? "review-zero" : "review-grid",
      }),
      text,
    );
  }
  tick("Мат Б", whiteMateY);
  for (const ratio of [1, 0.5, 0, -0.5, -1]) {
    const amount = (ratio * limit) / 100;
    tick((amount > 0 ? "+" : "") + amount, zeroLineY - scoreHalfHeight * ratio);
  }
  tick("Мат Ч", blackMateY);
  const fractions = compact ? [0.5, 1] : [0.25, 0.5, 0.75, 1];
  const labels = new Set([
    0,
    ...fractions.map((fraction) => Math.round(lastPly * fraction)),
  ]);
  for (const ply of labels) {
    const text = svg("text", {
      x: plyToX(ply),
      y: 273,
      "text-anchor": ply === lastPly ? "end" : "middle",
    });
    text.textContent = ply ? String(Math.ceil(ply / 2)) : "0";
    chart.append(text);
  }
  const axis = svg("text", {
    x: (plotLeft + plotRight) / 2,
    y: 292,
    "text-anchor": "middle",
  });
  axis.textContent = "Номер хода";
  chart.append(axis);
  chart.append(
    svg("polyline", {
      class: "review-score-line",
      points: points
        .map((point) => plyToX(point.ply) + "," + scoreToY(point.score))
        .join(" "),
    }),
  );
  for (const point of points) {
    const labels = moments[point.ply];
    if (!labels) continue;
    const dot = svg("circle", {
      cx: plyToX(point.ply),
      cy: scoreToY(point.score),
      r: 4,
      class: "review-key-dot",
    });
    const title = svg("title");
    title.textContent = point.label + " · " + labels.join(" · ");
    dot.append(title);
    chart.append(dot);
  }
  const marker = svg("line", { y1: 17, y2: 254, class: "review-selection" });
  const markerDot = svg("circle", { r: 5, class: "review-selected-dot" });
  chart.append(marker, markerDot);
  frame.append(
    chart,
    element(
      "small",
      "Верх графика — преимущество белых, низ — чёрных. Оценки в пешках.",
      "review-chart-note",
    ),
  );

  const slider = element("input");
  slider.type = "range";
  slider.min = "0";
  slider.max = String(points.length - 1);
  slider.setAttribute("aria-label", "Выбрать ход на графике оценки");
  frame.append(slider);
  let current = points[0];
  const closest = (ply: number) =>
    points.reduce((best, point) =>
      Math.abs(point.ply - ply) < Math.abs(best.ply - ply) ? point : best,
    );
  const show = (point: Point) => {
    caption.value = point.label + " · " + formatScore(point.score);
    slider.setAttribute("aria-valuetext", caption.value);
  };
  function select(ply: number) {
    current = closest(ply);
    show(current);
    slider.value = String(points.indexOf(current));
    marker.setAttribute("x1", String(plyToX(current.ply)));
    marker.setAttribute("x2", String(plyToX(current.ply)));
    markerDot.setAttribute("cx", String(plyToX(current.ply)));
    markerDot.setAttribute("cy", String(scoreToY(current.score)));
    chart.dataset.selectedPly = String(current.ply);
  }
  const pointFromPointer = (event: MouseEvent) => {
    const rect = chart.getBoundingClientRect();
    const relativeX = ((event.clientX - rect.left) * chartWidth) / rect.width;
    return closest(((relativeX - plotLeft) / plotWidth) * lastPly);
  };
  chart.addEventListener("pointermove", (event) =>
    show(pointFromPointer(event)),
  );
  chart.addEventListener("pointerleave", () => show(current));
  chart.addEventListener("click", (event) => jump(pointFromPointer(event).ply));
  slider.addEventListener("input", () =>
    jump(points[Number(slider.value)].ply),
  );
  return { frame, chart, slider, select };
}

const chartObservers = new WeakMap<HTMLElement, ResizeObserver>();

function responsiveChart(
  host: HTMLElement,
  points: Point[],
  moments: KeyMoments,
  lastPly: number,
  jump: (ply: number) => void,
) {
  const slot = element("div", "", "review-chart-slot");
  let width = 720;
  let selectedPly = 0;
  let plot = renderChart(points, moments, lastPly, jump, width);
  slot.append(plot.frame);

  const observer = new ResizeObserver(() => {
    const nextWidth = Math.round(plot.chart.getBoundingClientRect().width);
    if (!nextWidth || width === nextWidth) return;
    width = nextWidth;
    const restoreFocus = document.activeElement === plot.slider;
    plot = renderChart(points, moments, lastPly, jump, width);
    slot.replaceChildren(plot.frame);
    plot.select(selectedPly);
    if (restoreFocus) plot.slider.focus({ preventScroll: true });
  });
  observer.observe(slot);
  chartObservers.set(host, observer);
  return {
    slot,
    select(ply: number) {
      selectedPly = ply;
      plot.select(ply);
    },
  };
}

export function renderReview(
  host: HTMLElement,
  moves: ReviewMove[],
  names: Names | undefined,
  moments: KeyMoments,
  jump: (ply: number) => void,
) {
  chartObservers.get(host)?.disconnect();
  chartObservers.delete(host);
  host.replaceChildren();
  if (!names) return undefined;
  const analyzed = moves.filter((move) => move.before && move.after);
  if (!analyzed.length) {
    host.append(
      element(
        "p",
        "Запусти анализ Stockfish, чтобы увидеть оценки, качество ходов и ключевые моменты.",
        "review-empty",
      ),
    );
    return undefined;
  }
  const points: Point[] = [];
  const start = moves[0]?.before?.lines[0]?.white;
  if (start) points.push({ ply: 0, label: "Начало партии", score: start });
  for (const move of analyzed) {
    const score = move.after?.lines[0]?.white;
    if (score) points.push({ ply: move.ply, label: moveLabel(move), score });
  }
  const layout = element("div", "", "review-layout");
  const overview = element("div", "", "review-position");
  const chart = points.length
    ? responsiveChart(host, points, moments, moves.at(-1)?.ply ?? 0, jump)
    : undefined;
  if (chart) overview.append(chart.slot);
  const keyMoves = element("div", "", "review-key-moves");
  keyMoves.append(element("h3", "Ключевые моменты"));
  if (!Object.keys(moments).length)
    keyMoves.append(element("p", "В доступном анализе ключевых моментов нет."));
  for (const move of analyzed) {
    const tags = moments[move.ply];
    if (!tags) continue;
    const button = element("button", "", "review-moment");
    button.dataset.reviewPly = String(move.ply);
    const heading = element("strong", moveLabel(move));
    if (move.quality) heading.prepend(qualityBadge(move.quality));
    button.append(heading, element("small", tags.join(" · ")));
    button.onclick = () => jump(move.ply);
    keyMoves.append(button);
  }
  overview.append(keyMoves);
  const stats = element("div", "", "review-players");
  stats.append(
    element("h3", "Сравнение игроков"),
    comparison(moves, names),
    element(
      "small",
      "ACPL — средняя потеря оценки в сантипешках. Матовые оценки в ACPL не входят.",
      "review-chart-note",
    ),
  );
  layout.append(overview, stats);
  host.append(layout);
  return chart?.select;
}
