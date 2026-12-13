"""Select the moments shared by the review chart and annotated PGN."""

from collections import defaultdict


def key_moments(rows: list[dict]) -> dict[int, list[str]]:
    labels = defaultdict(list)

    def add(move, label):
        if move is not None:
            labels[move["ply"]].append(label)

    ranked_loss = sorted(
        rows, key=lambda move: (move["cpl"] is None, move["cpl"] or 0), reverse=True
    )
    for color, side in (("white", "белых"), ("black", "чёрных")):
        blunder = next(
            (
                move
                for move in ranked_loss
                if move["color"] == color and move.get("quality") == "blunder"
            ),
            None,
        )
        add(blunder, f"Главный зевок {side}")

    largest_swing = 0
    swing_move = None
    last_advantage = None
    reversal = None
    for move in rows:
        before = move["before"]["lines"][0]["white"]["cp"]
        after = move["after"]["lines"][0]["white"]["cp"]
        if before is None or after is None:
            continue
        swing = abs(after - before)
        if swing > largest_swing:
            largest_swing = swing
            swing_move = move
        if abs(after) >= 150:
            advantage = "white" if after > 0 else "black"
            if last_advantage and advantage != last_advantage:
                reversal = move
            last_advantage = advantage

    add(swing_move, f"Наибольший сдвиг оценки · {largest_swing} cp")
    add(reversal, "Смена преимущества")
    for move in [row for row in ranked_loss if row.get("quality") == "miss"][:3]:
        add(move, "Упущенная возможность")
    brilliant_moves = [move for move in rows if move.get("quality") == "brilliant"]
    for move in brilliant_moves:
        add(move, "Блестящее решение")
    great_limit = max(0, 3 - len(brilliant_moves))
    great_moves = [move for move in rows if move.get("quality") == "great"]
    for move in great_moves[:great_limit]:
        add(move, "Отличное решение")
    if not labels and rows:
        # A forced line may contain only mate scores, with no numerical swing.
        terminal = rows[-1]["after"].get("terminal")
        if terminal == "CHECKMATE":
            add(rows[-1], "Мат на доске")

    return dict(labels)
