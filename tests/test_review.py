import pytest

from src.analyzer.review import key_moments


@pytest.mark.parametrize("brilliant_count", [0, 1, 4])
def test_key_moments_prioritize_brilliancies_over_earlier_great_moves(brilliant_count):
    qualities = ["great"] * 3 + ["brilliant"] * brilliant_count
    score = {"lines": [{"white": {"cp": 0}}]}
    rows = [
        {
            "ply": ply,
            "color": "white" if ply % 2 else "black",
            "quality": quality,
            "cpl": 0,
            "before": score,
            "after": score,
        }
        for ply, quality in enumerate(qualities, 1)
    ]

    moments = key_moments(rows)

    assert moments == {
        **{ply: ["Блестящее решение"] for ply in range(4, 4 + brilliant_count)},
        **{
            ply: ["Отличное решение"]
            for ply in range(1, max(0, 3 - brilliant_count) + 1)
        },
    }
