"""Read standard chess mainlines without starting an engine."""

import io
import json
import re
from pathlib import Path
from uuid import uuid4

import chess
import chess.pgn

from src.models.game_metadata import GameMetaData
from src.models.game_report import GameReport
from src.models.move import Move

REPORTS_DIR = Path(__file__).resolve().parents[2] / "data" / "processed_games"
MAX_BYTES = 512_000
MAX_GAMES = 20
MAX_PLIES = 400


def load_game_report(file) -> dict:
    report = json.loads(Path(file).read_text(encoding="utf-8"))
    return {
        "game_id": report["game_id"],
        "metadata": report["metadata"],
        **{k: report["metadata"].get(k) for k in ("white", "black", "result")},
        "moves_list": report["moves"],
    }


def validate_game_report(load_game_result: dict) -> bool:
    try:
        GameReport.model_validate(
            {**load_game_result, "moves": load_game_result["moves_list"]},
            extra="ignore",  # Saved reports can also contain full engine evidence.
        )
        return all(
            load_game_result.get(k) for k in ("white", "black", "result")
        ) and all(
            m.get(k)
            for m in load_game_result["moves_list"]
            for k in ("fen_before", "fen_after", "san", "uci")
        )
    except (ValueError, KeyError, TypeError):
        return False


def _rating(value):
    return int(value) if value and re.fullmatch(r"[0-9]{1,4}", value) else None


def _header_text(headers, name, default=None):
    value = headers.get(name, default)
    if value is None:
        return None
    return re.sub(r'\\(["\\])', r"\1", value)


def _parse(game, original):
    if game.errors:
        raise ValueError(str(game.errors[0]))
    # python-chess skips unrecognised tokens. Reject leftover movetext explicitly.
    body = re.sub(
        r"(?m)^\s*\[[^\n]*\]\s*$|(?m:^[%;][^\n]*)|\{[^}]*\}|;[^\n]*", " ", original
    )
    if "{" in body or "}" in body:
        raise ValueError("Незакрытый комментарий PGN")
    remainder = chess.pgn.MOVETEXT_REGEX.sub(" ", body)
    if re.sub(r"\d+\.+|[+#\s.]", "", remainder):
        raise ValueError("Неизвестный текст в записи ходов")
    board = game.board()
    if type(board) is not chess.Board or board.chess960 or not board.is_valid():
        raise ValueError("Недопустимая начальная позиция или вариант шахмат")
    headers = game.headers
    metadata = GameMetaData(
        white=_header_text(headers, "White", "?"),
        black=_header_text(headers, "Black", "?"),
        white_elo=_rating(headers.get("WhiteElo")),
        black_elo=_rating(headers.get("BlackElo")),
        result=headers.get("Result", "*"),
        eco=headers.get("ECO"),
        event=_header_text(headers, "Event"),
        date=headers.get("Date"),
        source=_header_text(headers, "Source"),
        time_control=_header_text(headers, "TimeControl"),
        initial_comment=game.comment or None,
    )
    initial = board.fen()
    moves = []
    for ply, node in enumerate(game.mainline(), 1):
        move = node.move
        if ply > MAX_PLIES or move not in board.legal_moves:
            raise ValueError("Превышен лимит полуходов или встретился нелегальный ход")
        fields = {
            "ply": ply,
            "move_number": board.fullmove_number,
            "color": "white" if board.turn else "black",
            "san": board.san(move),
            "uci": move.uci(),
            "fen_before": board.fen(),
            "comment": node.comment or None,
            "clock_seconds": node.clock(),
        }
        board.push(move)
        moves.append(Move(**fields, fen_after=board.fen()).model_dump())
    if not moves and not re.search(r"(?m)^\s*\[", original):
        raise ValueError("В записи нет партии")
    return {
        "game_id": str(uuid4()),
        "initial_fen": initial,
        "metadata": metadata.model_dump(),
        "moves": moves,
    }


def parse_pgn(text: str) -> dict:
    if len(text.encode("utf-8")) > MAX_BYTES or not text.strip():
        raise ValueError("Введите PGN размером до 512 КБ")
    text = text.lstrip("\ufeff")
    stream = io.StringIO(text)
    games, errors = [], []
    while True:
        game_start = stream.tell()
        game = chess.pgn.read_game(stream)
        if game is None:
            break
        game_number = len(games) + len(errors) + 1
        if game_number > MAX_GAMES:
            raise ValueError("За один импорт можно добавить до 20 партий")
        try:
            games.append(_parse(game, text[game_start : stream.tell()]))
        except ValueError as exc:
            errors.append({"game": game_number, "message": str(exc)})
    return {"games": games, "errors": errors}


def parse_file(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("PGN превышает 512 КБ")
    return parse_pgn(data.decode("utf-8-sig"))


def analyze_pgn(file_path, reports_dir=REPORTS_DIR, engine_path=None) -> list[dict]:
    from src.analyzer.stockfish import Settings, analyze_game, engine_session

    games = parse_file(file_path)["games"]
    if games:
        directory = Path(reports_dir)
        directory.mkdir(parents=True, exist_ok=True)
        settings = Settings(depth=12)
        with engine_session(settings, engine_path) as engine:
            for game in games:
                game["moves"] = analyze_game(game, engine, settings)
                report_path = directory / f"game_report_{game['game_id']}.json"
                report_path.write_text(
                    json.dumps(game, ensure_ascii=False, indent=2), encoding="utf-8"
                )
    return games
