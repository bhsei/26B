import re

import pytest

from src.ai.evaluate import load_cases
from src.ai.gemini_common import EXAMPLES_RULE, PLACE_RULE, ROOT, SYSTEM_PROMPT
from src.ai.providers import PLACE_SYMBOLS, Request, system_prompt


@pytest.mark.parametrize("symbols", [[place] for place in sorted(PLACE_SYMBOLS)])
def test_a_place_alone_asks_for_directions(symbols):
    assert system_prompt(Request(symbols)) == SYSTEM_PROMPT + PLACE_RULE


def test_several_places_also_ask_for_directions():
    assert PLACE_RULE in system_prompt(Request(["hospital", "bus_stop"], scene_hint="Street"))


@pytest.mark.parametrize(
    "request_",
    [
        Request(["hospital"], intention="I do not want to go there"),
        Request(["hospital"], intention="Where is it?"),
        Request(["hospital", "water"]),
        Request(["water"], scene_hint="A hospital"),
        Request([], scene_hint="hospital"),
        Request([]),
    ],
)
def test_other_requests_keep_the_evaluated_prompt(request_):
    assert system_prompt(request_) == SYSTEM_PROMPT


def test_no_evaluation_case_gets_the_place_rule():
    # The results of the evaluation report stay valid only while this holds.
    for case in load_cases("full"):
        request = Request(
            case["symbols"],
            intention=case["intention"],
            scene_hint=case["scene_hint"],
            examples=case.get("examples", []),
        )
        expected = SYSTEM_PROMPT + (EXAMPLES_RULE if request.examples else "")
        assert system_prompt(request) == expected, case["id"]


def test_place_symbols_match_the_street_board():
    script = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    street = script[script.index('keywords: ["street"') :]
    street = street[: street.index("]\n  }")]
    assert set(re.findall(r'symbol: "([^"]+)"', street)) == PLACE_SYMBOLS
