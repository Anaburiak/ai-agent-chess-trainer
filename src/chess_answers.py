"""Recognize short questions that can be answered from exact chess facts."""

import asyncio
import re
from dataclasses import dataclass

import chess

from src.analyzer.move_effects import (
    NOTATION,
    NUMBERED_TURN,
    matching_moves,
    mentioned_moves,
    normalized_move,
    principal_reply,
)
from src.analyzer.stockfish import profile
from src.coach_tools import continuation_variant
from src.service import board_at

GAIN_AMOUNT = re.compile(
    r"\b(?:наибольш\w*|максимальн\w*|больше всего|сам\w* больш\w*)\b"
)
GAIN_METRIC = re.compile(r"\b(?:прирост\w*|улучш\w*) (?:в )?оценк\w*\b")
PLAYED = re.compile(r"\b(?:сыгранн\w*|дал\w*|принес\w*)\b")
FOLLOW_UP = re.compile(r"\b(?:почему|объясни\w*|сравни\w*|если)\b")
SIDE = re.compile(r"\b(?:белых|белые|белыми|черных|черные|черными)\b")

LEGALITY = re.compile(r"\b(?:можно ли|легален ли|нельзя|мешает|перекрывает)\b")
LEGALITY_QUESTION = re.compile(
    r"\b(?:можно ли|легален ли|"
    r"(?:может|можем|могут)(?: ли)?(?: (?:белые|ч[её]рные))? сыграть)\b",
    re.IGNORECASE,
)
MOVE_SQUARES = re.compile(r"\b(?:с|из) ([a-h][1-8]) (?:на|в) ([a-h][1-8])\b")
INITIAL_POSITION = re.compile(r"\bначальн(?:ой|ую|ая) позици\w*\b")
ALTERNATIVE = re.compile(
    r"\b(?:если\s+(?:бы|(?:(?:белые|ч[её]рные)\s+)?сыгра\w+)"
    r"|вместо|покажи\s+(?:продолжение|вариант))\b",
    re.IGNORECASE,
)
CURRENT_POSITION = re.compile(
    r"\b(?:сейчас|текущ\w+ (?:позици\w+|доск\w+))\b", re.IGNORECASE
)
PLAYED_MOVE_IMPROVEMENT = re.compile(
    r"\b(?:сыграть лучше|лучше (?:было )?сыграть|какой ход (?:был бы |был )?лучше)\b",
    re.IGNORECASE,
)
BRILLIANT_LABEL = re.compile(
    r"\b(?:бриллиант\w*|блестящ\w*|brilliant)\b", re.IGNORECASE
)
EXERCISE_REQUEST = re.compile(r"\b(?:упражн|задач)\w*", re.IGNORECASE)
INSTEAD_OF = re.compile(r"\bвместо\s+", re.IGNORECASE)
PIECES = {
    chess.PAWN: "пешка",
    chess.KNIGHT: "конь",
    chess.BISHOP: "слон",
    chess.ROOK: "ладья",
    chess.QUEEN: "ферзь",
    chess.KING: "король",
}
CAPTURED_PIECES = {
    chess.PAWN: "пешку",
    chess.KNIGHT: "коня",
    chess.BISHOP: "слона",
    chess.ROOK: "ладью",
    chess.QUEEN: "ферзя",
    chess.KING: "короля",
}
PIECE_INSTRUMENTAL = {
    "слоном": chess.BISHOP,
    "ладьей": chess.ROOK,
    "ферзем": chess.QUEEN,
    "пешкой": chess.PAWN,
    "конем": chess.KNIGHT,
    "королем": chess.KING,
}


@dataclass(frozen=True)
class CandidateMove:
    ply: int
    board: chess.Board
    notation: str
    color: str | None


def mentioned_colors(words):
    return {
        "white" if word.startswith("бел") else "black" for word in SIDE.findall(words)
    }


def gain_color(question):
    words = question.casefold().replace("ё", "е")
    if not (
        re.search(r"\bход(?:ов|ы)?\b", words)
        and GAIN_AMOUNT.search(words)
        and GAIN_METRIC.search(words)
        and PLAYED.search(words)
        and not FOLLOW_UP.search(words)
    ):
        return None
    colors = mentioned_colors(words)
    if len(colors) > 1:
        return None
    return next(iter(colors), "either")


def gain_answer(move):
    if move is None:
        return "В отчёте нет ходов с численной оценкой до и после хода."

    color = move["color"]
    suffix = ". " if color == "white" else "…"
    side = "белых" if color == "white" else "чёрных"
    label = f"{move['move_number']}{suffix}{move['san']}"
    gain = move["gain_cp"]
    change = f"{move['before_cp']:+} → {move['after_cp']:+} за {side}"
    if gain <= 0:
        return f"Положительного прироста нет. Максимум — **{label}**, {gain:+} cp ({change})."
    return f"**{label}** дал наибольший прирост — **{gain:+} cp** ({change})."


def blocked_move_answer(question, board):
    words = question.casefold().replace("ё", "е")
    squares = MOVE_SQUARES.findall(words)
    if len(squares) != 1 or not LEGALITY.search(words) or re.search(r"\bесли\b", words):
        return None

    if INITIAL_POSITION.search(words):
        board = board.root()
    origin, target = map(chess.parse_square, squares[0])
    piece = board.piece_at(origin)
    if not piece or piece.color != board.turn:
        return None

    named_pieces = {
        PIECE_INSTRUMENTAL[word] for word in words.split() if word in PIECE_INSTRUMENTAL
    }
    if named_pieces and named_pieces != {piece.piece_type}:
        return None

    same_file = chess.square_file(origin) == chess.square_file(target)
    same_rank = chess.square_rank(origin) == chess.square_rank(target)
    straight = same_file or same_rank
    if piece.piece_type not in (chess.QUEEN, chess.ROOK if straight else chess.BISHOP):
        return None

    occupied_between = chess.between(origin, target) & board.occupied
    if not occupied_between:
        return None

    blocker = min(
        chess.scan_forward(occupied_between),
        key=lambda square: chess.square_distance(origin, square),
    )
    occupying_piece = board.piece_at(blocker)
    color = "белых" if occupying_piece.color == chess.WHITE else "чёрных"
    return (
        f"Нет. Путь перекрывает {PIECES[occupying_piece.piece_type]} {color} "
        f"на **{chess.square_name(blocker)}**."
    )


def referenced_played_move(question, moves, ply):
    named = mentioned_moves(question, moves, ply)
    if named:
        return named[0] if len(named) == 1 else None
    if not ply or NOTATION.search(question) or NUMBERED_TURN.search(question):
        return None
    selected = moves[ply - 1]
    colors = mentioned_colors(question.casefold().replace("ё", "е"))
    return selected if not colors or selected["color"] in colors else None


def brilliant_move(question, moves, ply):
    if not BRILLIANT_LABEL.search(question) or EXERCISE_REQUEST.search(question):
        return None
    if not re.search(
        r"\b(?:почему|объясни\w*|за что|в ч[её]м)\b", question, re.IGNORECASE
    ):
        return None
    return referenced_played_move(question, moves, ply)


def brilliant_evidence(analysis, board_after):
    line = analysis["after"]["lines"][0]
    return {
        "first_choice_before_move": analysis["best_move_san"],
        "mover_score_before_cp": analysis["player_before"]["cp"],
        "mover_score_after_cp": analysis["player_after"]["cp"],
        "verified_line": principal_reply(board_after, line["pv_uci"], limit=5),
    }


def brilliant_answer(game, analysis, mode):
    separator = ". " if analysis["color"] == "white" else "…"
    label = f"{analysis['move_number']}{separator}{analysis['san']}"
    if analysis.get("quality") != "brilliant":
        quality = analysis.get("quality_label")
        status = f"получил метку «{quality}»" if quality else "пока без метки"
        answer = f"В этом анализе **{label}** {status}."
        if mode == "quick":
            answer += " Метку за проверенную жертву можно получить в глубоком анализе."
        return answer

    board = board_at(game, analysis["ply"])
    evidence = brilliant_evidence(analysis, board)
    replies = evidence["verified_line"]
    pv = analysis["after"]["lines"][0]["pv_uci"][: len(replies)]
    verified_moves = [chess.Move.from_uci(uci) for uci in pv]
    capture_offer, response = verified_moves[:2]
    position = board.copy(stack=False)
    position.push(capture_offer)
    gives_check = position.gives_check(response)
    position.push(response)

    offered = board.piece_type_at(chess.Move.from_uci(analysis["uci"]).to_square)
    mover_is_white = analysis["color"] == "white"
    opponent = "чёрные" if mover_is_white else "белые"
    answer = (
        f"Если {opponent} возьмут {CAPTURED_PIECES[offered]} ходом **{replies[0]['san']}**, "
        f"последует **{replies[1]['san']}**"
    )
    continuation = verified_moves
    for index in range(1, len(replies), 2):
        if victim := replies[index]["captures"]:
            continuation = verified_moves[: index + 1]
            victim_type = chess.PIECE_NAMES.index(victim)
            piece = CAPTURED_PIECES[victim_type]
            target = verified_moves[index].to_square
            attacker = position.piece_at(response.to_square)
            attacked = position.piece_at(target)
            if (
                gives_check
                and attacker
                and attacked == chess.Piece(victim_type, position.turn)
                and target in position.attacks(response.to_square)
            ):
                square = chess.square_name(target)
                answer += f" — вилка, {PIECES[attacker.piece_type]} даёт шах и атакует {piece} на {square}."
            elif index == 1:
                answer += f" со взятием. В этом ответе забирают {piece}."
            else:
                check = " с шахом" if gives_check else ""
                answer += f"{check}. В этой линии затем забирают {piece} ходом **{replies[index]['san']}**."
            break
    else:
        answer += " с шахом." if gives_check else "."

    score = evidence["mover_score_after_cp"]
    side = "белых" if mover_is_white else "чёрных"
    answer += (
        f" Линия Stockfish после **{label}** — **{board.variation_san(continuation)}**. "
        f"Оценка после жертвы — **{score:+} cp** за {side}."
    )
    return answer


def improvement_move(question, moves, ply):
    """Resolve a request for a better choice at a recorded move."""
    if (
        not PLAYED_MOVE_IMPROVEMENT.search(question)
        or CURRENT_POSITION.search(question)
        or EXERCISE_REQUEST.search(question)
    ):
        return None
    return referenced_played_move(question, moves, ply)


def improvement_answer(game, row):
    ply = row["ply"] - 1
    origin = board_at(game, ply)
    best = row["before"]["lines"][0]
    best_san = best["pv_san"][0]
    separator = ". " if origin.turn else "…"
    number = f"{origin.fullmove_number}{separator}"
    if best["pv_uci"][0] == row["uci"]:
        return f"Stockfish тоже выбирает **{number}{best_san}**.", []

    answer = (
        f"Вместо **{number}{row['san']}** Stockfish предлагает **{number}{best_san}**."
    )
    alternative = origin.parse_uci(best["pv_uci"][0])
    captured = origin.piece_type_at(alternative.to_square)
    if origin.is_en_passant(alternative):
        answer += " Это взятие на проходе."
    elif origin.is_capture(alternative) and captured:
        square = chess.square_name(alternative.to_square)
        answer += f" Этот ход берёт {CAPTURED_PIECES[captured]} на {square}."

    after = row["after"]["lines"][0]
    reply = " ".join(after["pv_san"][:5])
    opponent = "black" if origin.turn else "white"
    if reply and after[opponent]["mate_winning"]:
        side = "белые" if opponent == "white" else "чёрные"
        distance = abs(after[opponent]["mate"])
        answer += (
            f" После сыгранного хода {side} форсируют мат в {distance} — **{reply}**."
        )
    elif reply:
        answer += f" После сыгранного хода линия Stockfish — **{reply}**."

    variant = continuation_variant(ply, origin, [], [], row["before"])
    return answer, [variant]


def candidate_start(question, game, board, ply, *, has_preview, show_line):
    """Find the starting board for a move to check or play out."""
    current = CURRENT_POSITION.search(question)
    if not show_line and not (current and LEGALITY_QUESTION.search(question)):
        return None

    instead = INSTEAD_OF.search(question)
    replaced = NOTATION.match(question, instead.end()) if instead else None
    proposals = [
        token
        for token in NOTATION.finditer(question)
        if not replaced or token.span() != replaced.span()
    ]
    if len(proposals) != 1:
        return None

    proposal = proposals[0]
    notation = normalized_move(proposal["move"])
    words = question.casefold().replace("ё", "е")
    sides = mentioned_colors(words)
    if len(sides) > 1:
        return None
    color = next(iter(sides), None)
    reference = replaced or proposal
    number = int(reference["number"]) if reference["number"] else None
    dots = reference["dots"]
    color = ("white" if dots == "." else "black") if dots else color

    if current and not replaced and number is None:
        return CandidateMove(ply, board, notation, color)
    if INITIAL_POSITION.search(words):
        return CandidateMove(0, board.root(), notation, color)
    if replaced or number is not None:
        matches = matching_moves(
            game["moves"], replaced["move"] if replaced else None, number, color
        )
        selected = next((move for move in matches if move["ply"] == ply), None)
        selected = selected or (matches[0] if len(matches) == 1 else None)
        if selected:
            start_ply = selected["ply"] - 1
            return CandidateMove(start_ply, board_at(game, start_ply), notation, color)
        if replaced or number != board.fullmove_number:
            return None

    if (
        show_line
        and not has_preview
        and ply
        and color == game["moves"][ply - 1]["color"]
        and not current
    ):
        # The named side just moved. Analyze what it could have done instead.
        return CandidateMove(ply - 1, board_at(game, ply - 1), notation, color)
    return CandidateMove(ply, board, notation, color)


def legal_candidate(board, notation):
    try:
        move = board.parse_san(notation)
    except ValueError:
        return None
    if move not in board.legal_moves:
        return None
    if notation != move.uci() and ("x" in notation) != board.is_capture(move):
        return None
    return move


async def candidate_answer(library, candidate: CandidateMove, mode, *, show_line):
    board = candidate.board
    if candidate.color and candidate.color != chess.COLOR_NAMES[board.turn]:
        side = "белых" if board.turn else "чёрных"
        if not board.move_stack:
            return f"Сейчас открыта начальная позиция партии. Ход {side}.", []
        return f"В этой позиции ход {side}.", []

    move = legal_candidate(board, candidate.notation)
    if move is None:
        return f"Ход **{candidate.notation}** недопустим с этой позиции.", []

    san = board.san(move)
    separator = ". " if board.turn else "…"
    answer = f"**{board.fullmove_number}{separator}{san}** можно сыграть."
    capture = board.piece_at(move.to_square)
    if capture and capture.color != board.turn:
        side = "белых" if capture.color else "чёрных"
        square = chess.square_name(move.to_square)
        answer += f" На **{square}** стоит {PIECES[capture.piece_type]} {side}."

    after = board.copy()
    after.push(move)
    terminal = after.is_checkmate() or after.is_stalemate()
    if terminal:
        answer += " Это мат." if after.is_check() else " Это пат."
    if not show_line:
        return answer, []

    analysis = {"lines": []}
    if not terminal:
        try:
            analysis = await asyncio.to_thread(library.inspect, after, profile(mode))
        except RuntimeError:
            answer += " Stockfish пока не рассчитал продолжение."

    variant = continuation_variant(candidate.ply, board, [move.uci()], [san], analysis)
    first_line = next(iter(analysis["lines"]), None)
    if first_line and first_line["pv_uci"]:
        reply = after.parse_uci(first_line["pv_uci"][0])
        if reply.to_square == move.to_square and after.is_capture(reply):
            side = "Белые" if after.turn else "Чёрные"
            piece = CAPTURED_PIECES[after.piece_type_at(reply.to_square)]
            answer += f" {side} сразу берут {piece} ходом **{after.san(reply)}**."
        else:
            answer += f" Линия Stockfish — **{variant['label']}**."
    variants = [variant] if variant["start_step"] <= len(variant["uci"]) else []
    return answer, variants
