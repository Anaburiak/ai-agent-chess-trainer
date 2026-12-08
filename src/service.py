"""Local library and persistent engine evidence shared by HTTP and MCP."""

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

import chess

from src.analyzer.quality import decorated
from src.analyzer.stockfish import analyze_game, engine_binary, engine_session, position
from src.parser.pgn_parser import parse_file, parse_pgn

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "data/raw_games/g_byrne-fischer-1956-game-of-the-century.pgn"
ENGINE_SLOT = threading.BoundedSemaphore(1)


@lru_cache(maxsize=4)
def _fingerprint(path, size, modified):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def engine_key():
    path = engine_binary()
    stat = path.stat()
    return _fingerprint(path, stat.st_size, stat.st_mtime_ns)


def board_at(game, ply):
    if not 0 <= ply <= len(game["moves"]):
        raise ValueError("Полуход вне партии")
    board = chess.Board(game["initial_fen"])
    for row in game["moves"][:ply]:
        board.push_uci(row["uci"])
    return board


def parse_board(fen):
    board = chess.Board(fen)
    if not board.is_valid():
        raise ValueError("Недопустимая позиция")
    return board


def variation(fen, moves):
    board = parse_board(fen)
    if not 1 <= len(moves) <= 64:
        raise ValueError("Укажите от 1 до 64 ходов")
    uci_moves = []
    for token in moves:
        move = board.parse_san(token)
        if move not in board.legal_moves:
            raise ValueError("Недопустимый ход")
        uci_moves.append(move.uci())
        board.push(move)
    return {"uci": uci_moves, "fen": board.fen()}


class Library:
    def __init__(self, path=None):
        self.path = Path(
            path or os.getenv("CHESS_DB") or ROOT / "data/local/chess.sqlite3"
        )
        source = os.getenv("CHESS_OPENING_BOOK")
        entries = json.loads(Path(source).read_text(encoding="utf-8")) if source else []
        self.book = {
            (entry["fen"], entry["uci"]): entry["source"]
            for entry in entries
            if entry.get("source")
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS games(id TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, body TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS reports(id TEXT, mode TEXT, key TEXT, PRIMARY KEY(id,mode));
                CREATE TABLE IF NOT EXISTS chat(game_id TEXT PRIMARY KEY, body TEXT NOT NULL);
            """)
            if db.execute("INSERT OR IGNORE INTO state VALUES ('seeded')").rowcount:
                game = parse_file(DEMO)["games"][0]
                self.save(db, game, True)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            yield db

    @staticmethod
    def save(db, game, demo=False):
        game["demo"] = demo
        db.execute(
            "INSERT INTO games VALUES (?,?)",
            (game["game_id"], json.dumps(game, ensure_ascii=False)),
        )

    def import_text(self, text):
        result = parse_pgn(text)
        with self.db() as db:
            for game in result["games"]:
                self.save(db, game)
        return result

    def games(self):
        with self.db() as db:
            return [
                {
                    "game_id": game_id,
                    "metadata": json.loads(metadata_json),
                    "demo": bool(demo_flag),
                    "plies": ply_count,
                }
                for game_id, metadata_json, demo_flag, ply_count in db.execute(
                    """
                    SELECT id,
                           json_extract(body, '$.metadata'),
                           json_extract(body, '$.demo'),
                           json_array_length(body, '$.moves')
                    FROM games
                    ORDER BY rowid DESC
                    """
                )
            ]

    def get(self, id):
        with self.db() as db:
            row = db.execute("SELECT body FROM games WHERE id=?", (str(id),)).fetchone()
        if row is None:
            raise KeyError("Партия не найдена")
        return json.loads(row[0])

    def delete(self, id):
        with self.db() as db:
            if not db.execute("DELETE FROM games WHERE id=?", (str(id),)).rowcount:
                raise KeyError("Партия не найдена")
            db.execute("DELETE FROM chat WHERE game_id=?", (str(id),))

    def cached(self, key):
        with self.db() as db:
            row = db.execute("SELECT body FROM cache WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    @staticmethod
    def key(kind, board, moves, settings):
        data = ["v3", kind, board, moves, settings.model_dump(), engine_key()]
        return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()

    def compute(self, key, settings, operation):
        cached_result = self.cached(key)
        if cached_result is not None:
            return cached_result
        if not ENGINE_SLOT.acquire(timeout=1):
            raise RuntimeError("Движок занят. Повторите запрос позже")
        try:
            # Another request may have populated the cache while we waited.
            cached_result = self.cached(key)
            if cached_result is not None:
                return cached_result
            with engine_session(settings) as engine:
                result = operation(engine)
            with self.db() as db:
                db.execute(
                    "INSERT OR REPLACE INTO cache VALUES (?,?)",
                    (key, json.dumps(result, ensure_ascii=False)),
                )
            return result
        finally:
            ENGINE_SLOT.release()

    def game_key(self, game, settings):
        return self.key(
            "game", game["initial_fen"], [m["uci"] for m in game["moves"]], settings
        )

    def report(self, game, settings, progress=None):
        return self.compute(
            self.game_key(game, settings),
            settings,
            lambda engine: analyze_game(game, engine, settings, progress),
        )

    def analyzed(self, id, mode):
        with self.db() as db:
            report_entry = db.execute(
                "SELECT key FROM reports WHERE id=? AND mode=?", (str(id), mode)
            ).fetchone()
        return (
            [decorated(move, self.book) for move in self.cached(report_entry[0])]
            if report_entry
            else None
        )

    def inspect(self, board, settings):
        key = self.key(
            "position",
            board.root().fen(),
            [m.uci() for m in board.move_stack],
            settings,
        )
        return self.compute(
            key, settings, lambda engine: position(board, engine, settings)
        )


def critical(rows):
    return [
        row["ply"]
        for row in rows
        if row["classification"]
        in ("Ошибка", "Зевок", "Пропущенный мат", "Допущен мат")
    ]
