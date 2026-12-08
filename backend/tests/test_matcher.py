import json
from pathlib import Path

import pytest

from margono.matcher import Match, classify


CASES = json.loads((Path(__file__).parent / "fixtures" / "probe_responses.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_golden_probe_responses(case):
    url = "https://github.com/example"
    result = classify("github", url, url, case["status"], "text/html; charset=utf-8", case["body"].encode())
    assert result == Match(case["outcome"], case["reason"], case["status"])
