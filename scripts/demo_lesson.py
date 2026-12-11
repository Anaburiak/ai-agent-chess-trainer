"""Печатает урок по 1...c6 без сервера и без ключа.

Из корня репозитория, после копирования пакета:

    python scripts/demo_lesson.py
"""

from pathlib import Path

from src.rag.lesson import RagTrainer
from src.rag.search import WikibooksSearch

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = ROOT / "data" / "knowledge"


def main() -> None:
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
    print(lesson.explanation)
    print()
    for source in lesson.sources:
        print(source)
    if lesson.exercise is not None:
        print()
        print(lesson.exercise.question)
        print(lesson.exercise.fen)
        print("ответ для проверки движком:", " ".join(lesson.exercise.expected))


if __name__ == "__main__":
    main()
