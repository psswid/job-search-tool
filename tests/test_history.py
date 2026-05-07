# job_search/tests/test_history.py
import json
import os
import tempfile
import pytest
from job_search.discovery.history import load_seen, save_seen, is_seen, mark_seen


def make_tmp_file():
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
    tmp.close()
    return tmp.name


def test_load_seen_missing_file_returns_empty_set():
    result = load_seen("/nonexistent/path/seen.json")
    assert result == set()


def test_save_and_load_roundtrip():
    path = make_tmp_file()
    try:
        urls = {"https://example.com/a", "https://example.com/b"}
        save_seen(urls, path)
        loaded = load_seen(path)
        assert loaded == urls
    finally:
        os.unlink(path)


def test_is_seen_returns_false_for_new_url():
    seen = {"https://example.com/old"}
    assert is_seen("https://example.com/new", seen) is False


def test_is_seen_returns_true_for_known_url():
    seen = {"https://example.com/known"}
    assert is_seen("https://example.com/known", seen) is True


def test_mark_seen_adds_url():
    seen = set()
    mark_seen("https://example.com/new", seen)
    assert "https://example.com/new" in seen
