"""Проверяет цепочку, которую ждёт контракт: поиск, ссылка, одно упражнение."""

import chess

from src.rag.lesson import RagTrainer
from src.rag.models import Knowledge
from src.rag.retrieve import cosine_similarity
from src.rag.search import WikibooksSearch

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "data" / "knowledge"


def test_identical_vectors_have_similarity_one():
    assert cosine_similarity([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]) == 1.0


def test_empty_text_is_rejected():
    try:
        Knowledge(
            chunk_id="x",
            text="  ",
            metadata={
                "source": "Wikibooks",
                "url": "https://en.wikibooks.org/wiki/Chess/Tactics",
                "section": "Forks",
                "topic": "fork",
            },
        )
    except ValueError:
        return
    raise AssertionError("пустой текст не должен становиться фрагментом")


def test_fork_query_cites_wikibooks_fork():
    found = WikibooksSearch(KNOWLEDGE).search("это вилка?", limit=3)
    assert found
    assert all(
        isinstance(key, str) and isinstance(value, str)
        for row in found
        for key, value in row.items()
    )
    assert found[0]["topic"] == "fork"
    assert "Chess/Tactics" in found[0]["url"]
    assert "Forks_and_Double_Attacks" in found[0]["url"]


def test_caro_move_becomes_a_lesson_with_source_and_exercise():
    trainer = RagTrainer(WikibooksSearch(KNOWLEDGE), KNOWLEDGE)
    lesson = trainer.explain(
        {
            "history": ["e2e4"],
            "move": {
                "ply": 2,
                "color": "black",
                "san": "c6",
                "uci": "c7c6",
                "classification": "Хороший ход",
                "cpl": 0,
                "best_move_san": "c6",
            },
        },
        "Объясни этот ход",
    )
    assert lesson.sources
    assert any("1...c6" in url or "1._e4" in url for url in lesson.sources)
    assert any("lichess.org/practice" in url for url in lesson.sources)
    assert "Ботвинник" in lesson.explanation
    assert "Caro-Kann defence" in lesson.explanation
    assert "1.e4 c6 2.d4 d5" in lesson.explanation
    assert lesson.exercise is not None
    assert lesson.exercise.expected == ["d5"]
    board = chess.Board(lesson.exercise.fen)
    assert board.is_legal(board.parse_san(lesson.exercise.expected[0]))


def test_fork_question_wins_over_the_opening():
    trainer = RagTrainer(WikibooksSearch(KNOWLEDGE), KNOWLEDGE)
    lesson = trainer.explain(
        {
            "history": ["e2e4", "c7c6"],
            "move": {"ply": 8, "color": "white", "san": "Nf3", "uci": "g1f3"},
        },
        "Это вилка?",
    )
    assert any("Forks_and_Double_Attacks" in url for url in lesson.sources)
    assert lesson.exercise is not None
    assert lesson.exercise.expected == ["Nd6"]
