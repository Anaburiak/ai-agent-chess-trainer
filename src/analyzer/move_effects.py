"""Check concrete effects of a legal move on the board, without guessing intent."""

import re

import chess

NOTATION = re.compile(
    r"(?<!\w)(?:(?P<number>[1-9]\d*)\s*(?P<dots>…|\.{1,3})\s*)?"
    r"(?P<move>(?:[O0]-[O0](?:-[O0])?|[a-hавсен][1-8][a-hавсен][1-8][qrbn]?|"
    r"[KQRBNКФЛСК]?(?:[a-hавсен][1-8]?)?x?[a-hавсен][1-8](?:=[QRBNФЛСК])?)[+#]?)(?!\w)"
)
NOTATION_ALIASES = str.maketrans("ФЛСКавсен", "QRBNabceh")


# Limit long threat lists to the most valuable targets.
NUMBERED_TURN = re.compile(
    r"(?<!\w)([1-9]\d{0,8})(?:\s*[-–](?:й|м|ом|го|ый))?"
    r"\s+(?:полный\s+)?ход\w*(?:\s+(бел\w*|ч[её]рн\w*))?",
    re.IGNORECASE,
)

PIECE_PRIORITY = {
    chess.KING: 6,
    chess.QUEEN: 5,
    chess.ROOK: 4,
    chess.BISHOP: 3,
    chess.KNIGHT: 3,
    chess.PAWN: 1,
}


def normalized_move(notation):
    return notation.strip().translate(NOTATION_ALIASES).replace("0", "O").rstrip("+#?!")


def matching_moves(moves, notation=None, number=None, color=None):
    query = normalized_move(notation) if notation else None
    return [
        row
        for row in moves
        if (query is None or query in (normalized_move(row["san"]), row["uci"]))
        and (number is None or row["move_number"] == number)
        and (color is None or row["color"] == color)
    ]


def mentioned_moves(text, moves, selected_ply):
    """Match notation already present in the question to the game's recorded moves."""
    found = []
    for token in NOTATION.finditer(text):
        number = token.group("number")
        dots = token.group("dots")
        color = ("white" if dots == "." else "black") if dots else None
        candidates = matching_moves(
            moves, token.group("move"), int(number) if number else None, color
        )
        selected = next((row for row in candidates if row["ply"] == selected_ply), None)
        match = selected or (candidates[0] if len(candidates) == 1 else None)
        if match and match not in found:
            found.append(match)
        if len(found) == 2:
            break
    if found:
        return found
    for reference in NUMBERED_TURN.finditer(text):
        number, color_word = reference.groups()
        if color_word is None:
            sides = set(re.findall(r"\b(бел|ч[её]рн)\w*", text.lower()))
            color_word = next(iter(sides)) if len(sides) == 1 else None
        color = (
            None
            if color_word is None
            else ("white" if color_word.lower().startswith("бел") else "black")
        )
        candidates = matching_moves(moves, number=int(number), color=color)
        if len(candidates) == 1:
            return candidates
        selected = next((row for row in candidates if row["ply"] == selected_ply), None)
        if selected:
            return [selected]
    return []


def piece_on(board, square):
    piece = board.piece_at(square)
    return {
        "piece": chess.piece_name(piece.piece_type),
        "square": chess.square_name(square),
    }


def captures_on(board, attacker, target):
    """List legal captures on a square if this side could move in this position."""
    if board.turn != attacker:
        board = board.copy(stack=False)
        board.turn = attacker
        board.ep_square = None
    captures = list(board.generate_legal_captures(to_mask=chess.BB_SQUARES[target]))
    if board.ep_square is not None:
        captured_pawn_square = board.ep_square + (-8 if attacker == chess.WHITE else 8)
        if captured_pawn_square == target:
            captures.extend(board.generate_legal_ep())
    return [piece_on(board, capture.from_square) for capture in captures[:4]]


def new_attacks(before, after, attacker, move):
    targets = []
    for target, piece in after.piece_map().items():
        if piece.color == attacker:
            continue
        for square in after.attackers(attacker, target):
            previous_square = move.from_square if square == move.to_square else square
            if previous_square in before.attackers(attacker, target):
                continue
            targets.append(
                {
                    "attacker": piece_on(after, square),
                    "target": piece_on(after, target),
                    "target_color": "white" if piece.color else "black",
                }
            )
    targets.sort(
        key=lambda hit: PIECE_PRIORITY[
            after.piece_type_at(chess.parse_square(hit["target"]["square"]))
        ],
        reverse=True,
    )
    return targets[:4]


def move_effects(board, move):
    """Describe checks, captures, pins, and escapes with explicit squares."""
    side = board.turn
    opponent = not side
    after = board.copy(stack=False)
    san = board.san(move)
    was_in_check = board.is_check()
    castling = board.is_castling(move)
    capture_square = move.to_square
    if board.is_en_passant(move):
        capture_square -= 8 if side == chess.WHITE else -8
    captured = piece_on(board, capture_square) if board.is_capture(move) else None

    after.push(move)
    attackers_before = (
        []
        if board.piece_type_at(move.from_square) == chess.KING
        else (captures_on(board, opponent, move.from_square))
    )
    attackers_after = captures_on(after, opponent, move.to_square)
    escaped = None
    if attackers_before and not attackers_after:
        escaped = {
            "piece": piece_on(board, move.from_square),
            "to": chess.square_name(move.to_square),
            "attackers": attackers_before,
        }

    new_pins = [
        piece_on(after, square)
        for square, piece in after.piece_map().items()
        if piece.color == opponent
        and after.is_pinned(opponent, square)
        and (board.piece_at(square) != piece or not board.is_pinned(opponent, square))
    ]
    gained_control = after.attacks(move.to_square) - board.attacks(move.from_square)
    defended = gained_control & after.occupied_co[side] & ~after.kings
    center = gained_control & chess.SquareSet([chess.D4, chess.E4, chess.D5, chess.E5])
    return {
        "san": san,
        "color": "white" if side else "black",
        "moved_piece": piece_on(board, move.from_square),
        "to": chess.square_name(move.to_square),
        "captures": captured,
        "gives_check": after.is_check(),
        "checkmate": after.is_checkmate(),
        "escapes_check": was_in_check,
        "escapes_capture": escaped,
        "castling": castling,
        "promotion": chess.piece_name(move.promotion) if move.promotion else None,
        "new_attacks": new_attacks(board, after, side, move),
        "newly_defended": [piece_on(after, square) for square in defended][:4],
        "newly_controlled_center": [chess.square_name(square) for square in center],
        "newly_pinned_enemy_pieces": new_pins[:4],
        "can_be_captured_by": attackers_after,
    }


def principal_reply(board, pv, *, limit=3):
    """A short verified line including exactly what its moves capture."""
    after = board.copy(stack=False)
    reply = []
    for uci in pv[:limit]:
        move = after.parse_uci(uci)
        reply.append(
            {
                "san": after.san(move),
                "captures": "pawn"
                if after.is_en_passant(move)
                else (
                    chess.piece_name(after.piece_type_at(move.to_square))
                    if after.is_capture(move)
                    else None
                ),
            }
        )
        after.push(move)
    return reply
