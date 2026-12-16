"""Offline tests of the evaluation run and the scoring (no model is called)."""

import json

import pytest

from src.ai import score
from src.ai.chain import UsageStore
from src.ai.evaluate import DryProvider, Runner, answered, load_cases, read_records, run_file
from src.ai.providers import RateLimited, Request, Unavailable, make_result

CASES = {c["id"]: c for c in load_cases("full")}


class Scripted:
    """Answers from a list; an exception in the list is raised instead."""

    def __init__(self, outcomes, name="fake:model"):
        self.name = name
        self.outcomes = list(outcomes)
        self.requests = []

    def generate(self, request: Request, timeout_s=None):
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        text = outcome if isinstance(outcome, str) else json.dumps({"sentences": outcome})
        return make_result(request, text, image_analyzed=request.jpeg is not None, provider="x")


def runner(provider, tmp_path, cap=None, **options):
    waits = []
    made = Runner(
        provider,
        provider.name,
        tmp_path / "run.jsonl",
        UsageStore(tmp_path / "usage.json"),
        cap,
        pace_s=0.0,
        timeout_s=5.0,
        photo=lambda name: b"jpeg-" + name.encode(),
        sleep=waits.append,
        **options,
    )
    made.waits = waits
    return made


def cases(*ids):
    return [CASES[i] for i in ids]


def test_core_set_is_37_calls_and_full_set_88():
    assert sum(c.get("rounds", 1) for c in load_cases("core")) == 37
    assert sum(c.get("rounds", 1) for c in load_cases("full")) == 88


def test_record_keeps_raw_filtered_and_dropped_but_no_image(tmp_path):
    provider = Scripted([["Coffee without sugar, please.", "A sweet coffee, please."]])
    result = runner(provider, tmp_path).run(cases("CAFE-09"))
    record = read_records(tmp_path / "run.jsonl")[0]
    assert result["answered"] == 1 and record["status"] == "ok" and record["cold"]
    assert record["raw"] == ["Coffee without sugar, please.", "A sweet coffee, please."]
    assert record["sentences"] == ["Coffee without sugar, please."]
    assert record["dropped"] == [{"sentence": "A sweet coffee, please.", "reason": "lost negation"}]
    assert len(record["image_sha256"]) == 64 and record["image_analyzed"] is True
    assert "jpeg-" not in (tmp_path / "run.jsonl").read_text(encoding="utf-8")
    assert provider.requests[0].jpeg == b"jpeg-cafe_table"


def test_later_rounds_avoid_every_sentence_shown_before(tmp_path):
    provider = Scripted([["One."], ["Two."], ["Three."]])
    runner(provider, tmp_path).run(cases("CAFE-30"))
    assert [r.avoid for r in provider.requests] == [[], ["One."], ["One.", "Two."]]


def test_second_run_skips_answered_calls_and_repeats_failed_ones(tmp_path):
    first = Scripted([["Water, please."], Unavailable("x: HTTP 503")] * 1 + [Unavailable("x")] * 2)
    result = runner(first, tmp_path).run(cases("CAFE-01", "CAFE-02"))
    assert result["answered"] == 1 and result["calls_made"] == 4
    second = Scripted([["A coffee, please."]])
    result = runner(second, tmp_path).run(cases("CAFE-01", "CAFE-02"))
    assert result == {"wanted": 2, "answered": 2, "calls_made": 1, "stopped": ""}
    statuses = [r["status"] for r in read_records(tmp_path / "run.jsonl")]
    assert statuses == ["ok", "unavailable", "unavailable", "unavailable", "ok"]


def test_failed_first_round_skips_the_later_rounds(tmp_path):
    provider = Scripted([Unavailable("x")] * 3 + [["Coffee."]])
    result = runner(provider, tmp_path).run(cases("CAFE-29", "CAFE-02"))
    assert result["answered"] == 1 and [r.symbols for r in provider.requests][-1] == ["coffee"]


def test_daily_quota_stops_the_run_and_minute_quota_waits(tmp_path):
    provider = Scripted(
        [RateLimited("x: per-minute quota", retry_after_s=20), ["Water."], RateLimited("d", daily=True)]
    )
    made = runner(provider, tmp_path)
    result = made.run(cases("CAFE-01", "CAFE-02", "CAFE-05"))
    assert made.waits == [21] and result["answered"] == 1
    assert "daily quota" in result["stopped"] and len(provider.requests) == 3


def test_local_cap_counts_failed_calls_and_stops(tmp_path):
    provider = Scripted([["Water."], ["Coffee."], ["Never asked."]])
    result = runner(provider, tmp_path, cap=2).run(cases("CAFE-01", "CAFE-02", "CAFE-05"))
    assert result["answered"] == 2 and "cap 2" in result["stopped"]
    assert json.loads((tmp_path / "usage.json").read_text())["counts"] == {"fake:model": 2}


def test_run_stops_after_five_failed_cases(tmp_path):
    provider = Scripted([Unavailable("x: down")] * 40)
    ids = ["CAFE-01", "CAFE-02", "CAFE-03", "CAFE-04", "CAFE-05", "CAFE-06"]
    result = runner(provider, tmp_path).run(cases(*ids))
    assert "5 cases failed" in result["stopped"] and len(provider.requests) == 15


def test_answer_with_another_prompt_version_is_run_again(tmp_path):
    runner(Scripted([["Water."]]), tmp_path).run(cases("CAFE-01"))
    records = read_records(tmp_path / "run.jsonl")
    assert answered(records) and not answered([r | {"prompt_version": "old"} for r in records])


def test_run_file_name_has_no_path_characters(tmp_path):
    name = run_file("openrouter:google/gemma-4-31b-it:free", tmp_path).name
    assert name == "openrouter_google_gemma-4-31b-it_free.jsonl"


def test_dry_provider_answers_without_network():
    assert len(DryProvider().generate(Request(["water"])).sentences) == 3
    assert DryProvider().generate(Request([])).sentences == []


def test_flags_point_to_missing_forbidden_and_negation_words():
    assert score.sentence_flags(CASES["CAFE-01"], "Could I have some water, please?") == []
    flags = score.sentence_flags(CASES["CAFE-01"], "A coffee, please.")
    assert flags == ["expected word missing: water", "unexpected word: coffee"]
    assert "no negation word" in score.sentence_flags(CASES["CAFE-09"], "Coffee with sugar.")
    assert score.sentence_flags(CASES["CAFE-09"], "An unsweetened coffee, please.") == []
    assert score.sentence_flags(CASES["CAFE-01"], "No water, please.") == [
        "negation word in a wish that has none"
    ]


@pytest.mark.parametrize(
    ("change", "valid"),
    [
        ({}, True),
        ({"parsed": False, "raw": []}, False),
        ({"raw": ["One.", "Two.", "Three.", "Four."]}, False),
        ({"raw": ["x" * 301]}, False),
        ({"raw": ["Water.", "water."]}, False),
        ({"raw": ["Shown before."], "avoid": ["shown before."]}, False),
        ({"raw": ["我想要水。"]}, False),
        ({"raw": ["A café au lait, please."]}, True),
        ({"raw": []}, True),
    ],
)
def test_valid_answer(change, valid):
    record = {"parsed": True, "raw": ["Water, please."], "avoid": []} | change
    assert score.valid_answer(record) is valid


def make_runs(tmp_path):
    """Two models: the same answer on CAFE-01, different ones on the negation case."""
    answers = {
        "fake:a": [["Water, please."], ["Coffee without sugar.", "Coffee, sweet."]],
        "fake:b": [["Water, please."], ["No sugar in my coffee, please."]],
    }
    for name, outcomes in answers.items():
        made = runner(Scripted(outcomes, name), tmp_path)
        made.out = tmp_path / "runs" / f"{name[-1]}.jsonl"
        made.run(cases("CAFE-01", "CAFE-09"))
    return score.load_runs(tmp_path / "runs")


def test_export_is_blind_merges_equal_answers_and_keeps_dropped_sentences(tmp_path, monkeypatch):
    monkeypatch.setattr(score.eval_photos, "jpeg", lambda name: b"\xff\xd8fake")
    runs = make_runs(tmp_path)
    data, private = score.build_export(runs, CASES, "Test")
    public = json.dumps(data)
    assert "fake:a" not in public and "fake:b" not in public and "models" not in public
    water, sugar = data["items"]
    assert len(water["answers"]) == 1 and len(sugar["answers"]) == 2
    assert sorted(private["answers"][water["answers"][0]["aid"]]["models"]) == ["fake:a", "fake:b"]
    assert "Coffee, sweet." in [s["text"] for s in sugar["sentences"]]  # dropped, still rated
    assert sugar["negative_wish"] and not water["negative_wish"]
    assert data["photos"]["cafe_table"].startswith("data:image/jpeg;base64,")
    again, _ = score.build_export(runs, CASES, "Test")
    assert [i["answers"] for i in again["items"]] == [i["answers"] for i in data["items"]]


def test_page_embeds_the_data_once_and_cannot_break_out_of_the_script(tmp_path):
    data = {"export_id": "x", "items": [], "title": "</script><script>alert(1)</script>"}
    page = score.write_page(data, tmp_path).read_text(encoding="utf-8")
    assert score.PLACEHOLDER not in page and "</script><script>alert(1)" not in page
    assert '"export_id": "x"' in page


def rate(data, s1=2, s2="no", s3="kept", s4=3, change=None):
    """A full ratings file with the same value everywhere; `change` overrides by sentence."""
    change = change or {}
    sentences = {}
    for item in data["items"]:
        for sentence in item["sentences"]:
            base = {"S1": s1, "S2": s2, "S3": s3 if item["negative_wish"] else "n.a.", "S4": s4}
            sentences[f"{item['item_id']}|{sentence['sid']}"] = base | change.get(sentence["text"], {})
    answers = {
        a["aid"]: {"C1": 3, "C2": "n.a.", "C3": "yes", "C4": "yes"}
        for item in data["items"]
        for a in item["answers"]
    }
    return {"export_id": data["export_id"], "sentences": sentences, "answers": answers}


def test_metrics_count_passes_lost_negations_and_good_sentences_dropped(tmp_path, monkeypatch):
    monkeypatch.setattr(score.eval_photos, "jpeg", lambda name: b"\xff\xd8fake")
    runs = make_runs(tmp_path)
    data, private = score.build_export(runs, CASES, "Test")
    first = rate(data, change={"Coffee without sugar.": {"S1": 1}})
    lines = score.metrics(runs, CASES, private, [first], None)
    rows = {line.split(" | ")[0].strip("| "): line for line in lines if line.startswith("| fake")}
    # Model a: CAFE-09 has no sentence with S1 = 2 left, and a good sentence was dropped.
    assert "1 of 2 (50 %)" in rows["fake:a"] and "2 of 2 (100 %)" in rows["fake:b"]
    assert rows["fake:a"].split(" | ")[8] == "1"
    lost = rate(data, change={"No sugar in my coffee, please.": {"S3": "lost"}})
    lines = score.metrics(runs, CASES, private, [lost], None)
    row = next(line for line in lines if line.startswith("| fake:b"))
    assert row.split(" | ")[2] == "1" and "1 of 2" in row


def test_two_raters_use_the_stricter_value_until_the_third_member_settles(tmp_path, monkeypatch):
    monkeypatch.setattr(score.eval_photos, "jpeg", lambda name: b"\xff\xd8fake")
    runs = make_runs(tmp_path)
    data, private = score.build_export(runs, CASES, "Test")
    a, b = rate(data), rate(data, change={"Water, please.": {"S1": 0}})
    lines = score.metrics(runs, CASES, private, [a, b], None)
    row = next(line for line in lines if line.startswith("| fake:b"))
    assert "1 of 2" in row and row.split(" | ")[9] == "1"
    sentences, answers = score.differing_rows([a, b])
    assert len(sentences) == 1 and answers == set()
    lines = score.metrics(runs, CASES, private, [a, b], rate(data))
    assert "2 of 2" in next(line for line in lines if line.startswith("| fake:b"))
    assert any(line.startswith("Rater agreement") for line in lines)


def test_kappa_and_third_member_rule():
    assert score.kappa([(2, 2), (0, 0), (1, 1)]) == 1.0
    assert score.kappa([(2, 0), (0, 2)]) < 0
    assert score.kappa([]) is None
    assert score.kappa([(2, 2), (2, 2)]) == 1.0
    same = {"S1": 2, "S2": "no", "S3": "kept", "S4": 3}
    assert not score.needs_third(same, same | {"S4": 2})
    assert score.needs_third(same, same | {"S4": 1})
    assert score.needs_third(same, same | {"S2": "yes"})


def test_ratings_of_another_export_are_refused(tmp_path):
    path = tmp_path / "r.json"
    path.write_text(json.dumps({"export_id": "other", "sentences": {}, "answers": {}}))
    with pytest.raises(SystemExit):
        score.load_ratings([path], "this")
