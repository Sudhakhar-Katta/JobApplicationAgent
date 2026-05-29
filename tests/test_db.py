import json

import pytest

from backend import db


def test_get_question_frequency_returns_empty_when_file_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "QUESTION_FREQUENCY_PATH", tmp_path / "missing.json")

    assert db.get_question_frequency() == []


def test_get_question_frequency_sorts_by_count_then_question(monkeypatch, tmp_path):
    path = tmp_path / "question_frequency.json"
    path.write_text(
        json.dumps(
            [
                {"question": "b", "count": 1},
                {"question": "c", "count": 3},
                {"question": "a", "count": 3},
            ]
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(db, "QUESTION_FREQUENCY_PATH", path)

    assert db.get_question_frequency() == [
        {"question": "a", "count": 3},
        {"question": "c", "count": 3},
        {"question": "b", "count": 1},
    ]


def test_get_question_frequency_rejects_non_list(monkeypatch, tmp_path):
    path = tmp_path / "question_frequency.json"
    path.write_text(json.dumps({"question": "not a list"}), encoding="utf-8")
    monkeypatch.setattr(db, "QUESTION_FREQUENCY_PATH", path)

    with pytest.raises(ValueError):
        db.get_question_frequency()
