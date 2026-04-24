"""Unit tests for the recommendation response parser."""

import sys
import os
import json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from handler import parse_response


def test_parse_clean_json():
    raw = '{"summary": "ok", "recommendations": []}'
    result = parse_response(raw)
    assert result["summary"] == "ok"
    assert result["recommendations"] == []


def test_parse_markdown_fenced_json():
    raw = '```json\n{"summary": "ok", "recommendations": [{"title": "x"}]}\n```'
    result = parse_response(raw)
    assert result["summary"] == "ok"
    assert len(result["recommendations"]) == 1


def test_parse_json_with_surrounding_prose():
    raw = (
        "Here is my analysis:\n\n"
        '{"summary": "found 3 opportunities", "recommendations": []}\n\n'
        "Hope this helps!"
    )
    result = parse_response(raw)
    assert result["summary"] == "found 3 opportunities"
