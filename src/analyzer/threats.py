"""Tactical evidence backed by legal captures and explicit board comparisons."""

import chess

from src.analyzer.move_effects import PIECE_PRIORITY, move_effects, piece_on

SLIDING_PIECES = ("rook", "bishop", "queen")


def board_with_turn(board, attacker):
    if board.turn == attacker:
        return board.copy(stack=False)
    position = board.copy(stack=False)
    position.turn = attacker
    # En passant depends on the actual side to move.
    position.ep_square = None
    return position


def captures_by(board, attacker):
    position = board_with_turn(board, attacker)
    for move in position.generate_legal_captures():
        target = move.to_square
        if position.is_en_passant(move):
            target += -8 if attacker == chess.WHITE else 8
        piece = position.piece_at(target)
        if piece is not None and piece.piece_type != chess.KING:
            yield move, target


def capture_map(board, attacker):
    return {
        (move.from_square, target): move
        for move, target in captures_by(board, attacker)
    }


def describe_capture(board, attacker, move, target):
    position = board_with_turn(board, attacker)
    capture = {
        "attacker": piece_on(position, move.from_square),
        "target": piece_on(position, target),
        "capture_san": position.san(move),
    }
    position.push(move)
    recaptures = position.generate_legal_captures(
        to_mask=chess.BB_SQUARES[move.to_square]
    )
    capture["legal_recaptures"] = [position.san(reply) for reply in recaptures][:3]
    return capture


def mate_in_one(board, attacker):
    if board.turn != attacker and board.is_check():
        return []
    position = board_with_turn(board, attacker)
    mating = []
    for move in position.generate_legal_moves():
        if position.gives_check(move):
            san = position.san(move)
            if san.endswith("#"):
                mating.append(san)
    return mating[:3]


def top_captures(board, attacker, captures):
    ordered = sorted(
        captures.items(),
        key=lambda item: PIECE_PRIORITY[board.piece_type_at(item[0][1])],
        reverse=True,
    )
    return [
        describe_capture(board, attacker, move, target)
        for (_, target), move in ordered[:3]
    ]


def opened_threat_line(previous, capture, move_san, destination):
    """Format a verified causal chain when the move removes its own piece from a newly open line."""
    turn_punctuation = "…" if previous["color"] == "black" else ". "
    previous_label = f"{previous['move_number']}{turn_punctuation}{previous['san']}"
    return (
        f"{previous_label} освободил поле {capture['opened_by_vacating']}. "
        f"Теперь с {capture['attacker']['square']} возможно {capture['capture_san']} "
        f"со взятием на {capture['target']['square']}. "
        f"{move_san} уводит атакованную фигуру на {destination}."
    )


def tactical_context(board, move, detailed=False):
    """Describe the opponent's previous move and compare its threats against the response."""
    attacker = not board.turn
    after = board.copy(stack=False)
    after.push(move)
    before_threats = capture_map(board, attacker)
    after_threats = capture_map(after, attacker)
    history = board.copy()
    previous = None
    prior_origin = None
    created = {}
    if history.move_stack:
        prior_move = history.pop()
        prior_origin = prior_move.from_square
        previous = {
            "san": history.san(prior_move),
            "move_number": history.fullmove_number,
            "color": "white" if history.turn else "black",
        }
        old_threats = capture_map(history, attacker)
        created = {
            key: capture
            for key, capture in before_threats.items()
            if key not in old_threats
        }

    # Follow the same target when the selected move relocates an attacked piece.
    resolved = {}
    for key, capture in before_threats.items():
        attacker_square, target = key
        remaining_target = move.to_square if target == move.from_square else target
        if (attacker_square, remaining_target) not in after_threats:
            resolved[key] = capture
    resolved_created = {
        key: capture for key, capture in created.items() if key in resolved
    }
    answered = top_captures(board, attacker, resolved_created)
    if prior_origin is not None:
        for capture in answered:
            source = chess.parse_square(capture["attacker"]["square"])
            target = chess.parse_square(capture["target"]["square"])
            vacated_square = chess.BB_SQUARES[prior_origin]
            opened_ray = vacated_square & chess.between(source, target)
            if capture["attacker"]["piece"] in SLIDING_PIECES and opened_ray:
                capture["opened_by_vacating"] = chess.square_name(prior_origin)
    mate_before, mate_after = mate_in_one(board, attacker), mate_in_one(after, attacker)
    effects = move_effects(board, move)
    vacated_square = chess.BB_SQUARES[move.from_square]
    direct_attacks = [
        hit["target"]
        for hit in effects["new_attacks"]
        if hit["attacker"]["square"] == effects["to"]
        and hit["target"]["piece"] != "pawn"
    ]
    discovered_attacks = [
        hit
        for hit in effects["new_attacks"]
        if hit["attacker"]["square"] != effects["to"]
        and hit["attacker"]["piece"] in SLIDING_PIECES
        and vacated_square
        & chess.between(
            chess.parse_square(hit["attacker"]["square"]),
            chess.parse_square(hit["target"]["square"]),
        )
    ]
    result = {
        **effects,
        "previous_move": previous,
        "answers_new_threats": answered,
        "other_resolved_captures": top_captures(
            board,
            attacker,
            {key: capture for key, capture in resolved.items() if key not in created},
        ),
        "remaining_enemy_captures": top_captures(after, attacker, after_threats),
        "prevents_mate_in_one": mate_before if not mate_after else [],
        "allows_mate_in_one": mate_after,
        "fork_targets": direct_attacks if len(direct_attacks) >= 2 else [],
        "discovered_attacks": discovered_attacks,
        "only_legal_move": board.legal_moves.count() == 1,
    }
    escaped = effects["escapes_capture"]
    for capture in answered:
        if (
            escaped
            and capture.get("opened_by_vacating")
            and capture["target"] == escaped["piece"]
        ):
            result["verified_threat_chain"] = opened_threat_line(
                previous, capture, effects["san"], effects["to"]
            )
            break
    if detailed:
        result.update(
            fen_before=board.fen(),
            fen_after=after.fen(),
            enemy_captures_before=top_captures(board, attacker, before_threats),
            threats_created_by_previous_move=top_captures(board, attacker, created),
        )
    return result


def square_pressure(board, square):
    piece = board.piece_at(square)
    return {
        "square": chess.square_name(square),
        "piece": chess.piece_name(piece.piece_type) if piece else None,
        "pinned": bool(piece and board.is_pinned(piece.color, square)),
        "geometric_attackers": {
            name: [piece_on(board, source) for source in board.attackers(color, square)]
            for name, color in (("white", chess.WHITE), ("black", chess.BLACK))
        },
        "legal_captures": [
            describe_capture(board, not piece.color, move, square)
            for move, target in captures_by(board, not piece.color)
            if target == square
        ][:4]
        if piece
        else [],
    }
