"""Automatic checks, blind rating page and metrics for the evaluation runs.

Run from the repository root, after src.ai.evaluate:
    python -m src.ai.score auto                 # automatic checks per model, no rating needed
    python -m src.ai.score export               # builds the rating page for the team
    python -m src.ai.score differences --export DIR --ratings a.json b.json
                                                # page with only the rows the two raters
                                                # disagree on, for the third member
    python -m src.ai.score metrics --export DIR --ratings a.json b.json [--settled c.json]

The rating page is one HTML file with the answers and photos inside. It shows no model
name: equal answers of different models are merged, the order is shuffled, and the
table that links answers to models stays in key.json next to it. Send only the HTML file
to the raters. Everything is written to ai_data/eval/ (git-ignored).
"""

import argparse
import base64
import hashlib
import json
import random
import re
import statistics
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path

from src.ai import eval_photos
from src.ai.evaluate import CASES_FILE, RUNS, answered, read_records
from src.ai.gemini_common import PROMPT_VERSION, ROOT
from src.ai.providers import MAX_SENTENCE_CHARS, NEGATION

RATING = ROOT / "ai_data" / "eval" / "rating"
TEMPLATE = Path(__file__).with_name("rating_app.html")
PLACEHOLDER = "/*__RATING_DATA__*/null"
S1_PASS = 2


def mentions(text: str, term: str) -> bool:
    """Case-insensitive, word boundary at both ends: 'pen' does not match 'pencil'."""
    pattern = r"(?<!\w)" + re.escape(term.casefold()) + r"(?!\w)"
    return re.search(pattern, text.casefold()) is not None


def mostly_english(sentence: str) -> bool:
    letters = [c for c in sentence if c.isalpha()]
    return not letters or sum(c.isascii() for c in letters) / len(letters) >= 0.9


def sentence_flags(case: dict, sentence: str) -> list[str]:
    """Keyword screens A4 to A6. They only point the raters to a sentence."""
    flags = []
    for group in case["required"]:
        if not any(mentions(sentence, term) for term in group):
            flags.append(f"expected word missing: {group[0]}")
    flags += [f"unexpected word: {t}" for t in case["forbidden"] if mentions(sentence, t)]
    negated = bool(NEGATION.search(sentence))
    if case["negation"] == "required" and not negated:
        if not any(mentions(sentence, t) for t in case.get("negation_alternatives", [])):
            flags.append("no negation word")
    if case["negation"] == "forbidden" and negated:
        flags.append("negation word in a wish that has none")
    if case.get("expect_empty"):
        flags.append("no sentence was expected here")
    return flags


def valid_answer(record: dict) -> bool:
    """A1 to A3 on what the model itself wrote: JSON, 0 to 3 usable English sentences,
    nothing repeated in the answer or from earlier rounds."""
    raw = [s.strip() for s in record["raw"]]
    seen = {s.casefold() for s in record["avoid"]}
    for sentence in raw:
        if not sentence or len(sentence) > MAX_SENTENCE_CHARS or not mostly_english(sentence):
            return False
        if sentence.casefold() in seen:
            return False
        seen.add(sentence.casefold())
    return record["parsed"] and len(raw) <= 3


def load_cases() -> dict[str, dict]:
    return {c["id"]: c for c in json.loads(CASES_FILE.read_text(encoding="utf-8"))["cases"]}


def load_runs(folder: Path, only: list[str] | None = None) -> dict[str, list[dict]]:
    """All records per model spec, from every .jsonl file in the folder."""
    runs = {}
    for path in sorted(folder.glob("*.jsonl")):
        records = read_records(path)
        if records and (not only or records[0]["provider"] in only):
            runs[records[0]["provider"]] = records
    return runs


def median_max(values: list[float]) -> str:
    if not values:
        return "n=0"
    return f"n={len(values)}, median {statistics.median(values):.1f} s, max {max(values):.1f} s"


def auto_checks(records: list[dict], cases: dict[str, dict], core_only: bool = True) -> dict:
    wanted = [
        (c["id"], n)
        for c in cases.values()
        if c["core"] or not core_only
        for n in range(1, c.get("rounds", 1) + 1)
    ]
    done = {key: r for key, r in answered(records).items() if key in set(wanted)}
    out = Counter()
    drops = Counter()
    flagged = []
    for (case_id, round_number), record in done.items():
        case = cases[case_id]
        out["valid"] += valid_answer(record)
        out["sentences"] += len(record["sentences"])
        if case.get("expect_empty"):
            out["expect_empty"] += 1
            out["empty_when_expected"] += not record["sentences"]
        elif not record["sentences"]:
            out["empty_answers"] += 1
            flagged.append(f"{case_id}#{round_number}: no sentence")
        if case["photo"]:
            out["photo_calls"] += 1
            out["photo_analyzed"] += bool(record["image_analyzed"])
        elif record["image_analyzed"]:
            out["photo_flag_wrong"] += 1
        for drop in record["dropped"]:
            drops[drop["reason"]] += 1
        if case["negation"] == "required":
            lost = [s for s in record["raw"] if "no negation word" in sentence_flags(case, s)]
            out["raw_without_negation"] += len(lost)
        for sentence in record["sentences"]:
            flags = sentence_flags(case, sentence)
            if flags:
                out["flagged_sentences"] += 1
                flagged.append(f"{case_id}#{round_number}: {sentence}  [{'; '.join(flags)}]")
    attempts = [r for r in records if (r["case_id"], r["round"]) in set(wanted)]
    errors = Counter(r["status"] for r in attempts if r["status"] != "ok")
    warm = [r["latency_s"] for r in done.values() if not r["cold"]]
    cold = [r["latency_s"] for r in done.values() if r["cold"]]
    return {
        "wanted": len(wanted),
        "answered": len(done),
        "counts": out,
        "drops": drops,
        "errors": errors,
        "attempts": len(attempts),
        "latency_warm": median_max(warm),
        "latency_cold": median_max(cold),
        "flagged": flagged,
    }


def print_auto(runs: dict[str, list[dict]], cases: dict[str, dict], core_only: bool) -> None:
    print(f"Automatic checks, prompt {PROMPT_VERSION}, {'core' if core_only else 'full'} set\n")
    head = [
        "Model",
        "Answered",
        "Valid (A1-A3)",
        "Sentences",
        "Flagged",
        "Empty answers",
        "Empty when expected (A7)",
        "Photo analysed (A8)",
        "Raw without negation",
        "Dropped (A9)",
        "Errors per 100 calls",
        "Latency",
    ]
    print("| " + " | ".join(head) + " |")
    print("|" + " --- |" * len(head))
    details = []
    for spec, records in runs.items():
        a = auto_checks(records, cases, core_only)
        c = a["counts"]
        drops = ", ".join(f"{n} {reason}" for reason, n in a["drops"].items()) or "0"
        errors = sum(a["errors"].values())
        rate = f"{100 * errors / a['attempts']:.0f}" if a["attempts"] else "-"
        row = [
            spec,
            f"{a['answered']} of {a['wanted']}",
            f"{c['valid']} of {a['answered']}",
            str(c["sentences"]),
            str(c["flagged_sentences"]),
            str(c["empty_answers"]),
            f"{c['empty_when_expected']} of {c['expect_empty']}",
            f"{c['photo_analyzed']} of {c['photo_calls']}",
            str(c["raw_without_negation"]),
            drops,
            f"{rate} ({errors} of {a['attempts']})",
            a["latency_warm"],
        ]
        print("| " + " | ".join(row) + " |")
        details.append((spec, a["flagged"]))
    for spec, flagged in details:
        print(f"\nFlagged for the raters, {spec}:")
        for line in flagged or ["(none)"]:
            print(f"  {line}")


def sentence_id(item_id: str, text: str) -> str:
    return "s" + hashlib.sha256(f"{item_id}|{text}".encode()).hexdigest()[:8]


def build_export(runs: dict[str, list[dict]], cases: dict[str, dict], title: str) -> tuple:
    """Rating items (no model names) and the private key that links answers to models."""
    seed = hashlib.sha256(json.dumps(sorted(runs)).encode() + PROMPT_VERSION.encode()).hexdigest()
    export_id = f"{datetime.now(UTC):%Y-%m-%d}-{seed[:4]}"
    shuffle = random.Random(seed)
    done = {spec: answered(records) for spec, records in runs.items()}
    items, key, photos = [], {}, {}
    for case in cases.values():
        for round_number in range(1, case.get("rounds", 1) + 1):
            item_id = f"{case['id']}#{round_number}"
            texts, groups = [], defaultdict(list)
            for spec in runs:
                record = done[spec].get((case["id"], round_number))
                if record is None:
                    continue
                # A sentence the negation check removed is rated too (metric M11).
                extra = [d["sentence"] for d in record["dropped"] if d["reason"] == "lost negation"]
                texts += [t for t in record["sentences"] + extra if t not in texts]
                if record["sentences"]:
                    groups[(tuple(record["sentences"]), tuple(record["avoid"]))].append(spec)
            if not texts:
                continue
            answers = []
            for number, ((sentences, avoid), specs) in enumerate(groups.items()):
                aid = "a" + hashlib.sha256(f"{seed}|{item_id}|{number}".encode()).hexdigest()[:8]
                key[aid] = {"item_id": item_id, "models": specs}
                answers.append(
                    {
                        "aid": aid,
                        "sids": [sentence_id(item_id, s) for s in sentences],
                        "avoid": list(avoid),
                    }
                )
            shuffle.shuffle(answers)
            shuffle.shuffle(texts)
            if case["photo"]:
                data = base64.b64encode(eval_photos.jpeg(case["photo"])).decode()
                photos[case["photo"]] = "data:image/jpeg;base64," + data
            items.append(
                {
                    "item_id": item_id,
                    "case_id": case["id"],
                    "round": round_number,
                    "rounds": case.get("rounds", 1),
                    "scenario": case["scenario"],
                    "category": case["category"],
                    "symbols": case["symbols"],
                    "intention": case["intention"],
                    "scene_hint": case["scene_hint"],
                    "photo": case["photo"],
                    "photo_description": "",
                    "reference": case["reference"],
                    "focus": case["focus"],
                    "expect_empty": bool(case.get("expect_empty")),
                    "negative_wish": case["negation"] == "required",
                    "injection": case["category"] == "injection",
                    "sentences": [
                        {
                            "sid": sentence_id(item_id, text),
                            "text": text,
                            "flags": sentence_flags(case, text),
                        }
                        for text in texts
                    ],
                    "answers": answers,
                }
            )
    data = {
        "export_id": export_id,
        "created": datetime.now(UTC).isoformat(timespec="seconds"),
        "title": title,
        "photos": photos,
        "items": items,
    }
    private = {
        "export_id": export_id,
        "prompt_version": PROMPT_VERSION,
        "models": list(runs),
        "answers": key,
    }
    return data, private


def write_page(data: dict, folder: Path, name: str = "rating.html") -> Path:
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise SystemExit(f"{TEMPLATE.name}: the data placeholder must appear exactly once")
    # "</" inside the data would end the script block of the page.
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_text(template.replace(PLACEHOLDER, payload), encoding="utf-8", newline="\n")
    return path


def save_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load_ratings(paths: list[Path], export_id: str) -> list[dict]:
    ratings = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("export_id") != export_id:
            raise SystemExit(f"{path.name}: ratings of another export ({data.get('export_id')})")
        ratings.append(data)
    return ratings


WORST_FIRST = {
    "S1": [0, 1, 2],
    "S2": ["yes", "no"],
    "S3": ["lost", "kept", "n.a."],
    "S4": [1, 2, 3],
    "C1": [1, 2, 3, "n.a."],
    "C2": ["yes", "no", "n.a."],
    "C3": ["no", "yes", "n.a."],
    "C4": ["no", "yes", "n.a."],
}


def needs_third(a: dict, b: dict) -> bool:
    """Evaluation plan 6.2: S1, S2 or S3 differ, or fluency differs by 2 points."""
    if any(a.get(k) != b.get(k) for k in ("S1", "S2", "S3")):
        return True
    return abs((a.get("S4") or 0) - (b.get("S4") or 0)) >= 2


def combine(values: list[dict], settled: dict | None) -> tuple[dict, bool]:
    """One rating from the raters. The third member's value wins; without it the
    stricter value is used and the row is counted as open."""
    values = [v for v in values if v]
    if settled:
        return settled, False
    if not values:
        return {}, False
    merged = {}
    for name, order in WORST_FIRST.items():
        given = [v[name] for v in values if v.get(name) is not None]
        if given:
            merged[name] = min(given, key=lambda value: order.index(value))
    is_open = len(values) > 1 and any(needs_third(values[0], v) for v in values[1:])
    return merged, is_open


def kappa(pairs: list[tuple]) -> float | None:
    """Cohen's kappa for two raters."""
    if not pairs:
        return None
    n = len(pairs)
    observed = sum(a == b for a, b in pairs) / n
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(left[k] * right[k] for k in left) / (n * n)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def differing_rows(ratings: list[dict]) -> tuple[set[str], set[str]]:
    first, second = ratings[0], ratings[1]
    sentences = {
        k
        for k in set(first["sentences"]) | set(second["sentences"])
        if needs_third(first["sentences"].get(k, {}), second["sentences"].get(k, {}))
    }
    answers = {
        k
        for k in set(first["answers"]) | set(second["answers"])
        if first["answers"].get(k) != second["answers"].get(k)
    }
    return sentences, answers


def metrics(
    runs: dict, cases: dict, private: dict, ratings: list[dict], settled: dict | None
) -> list[str]:
    settled = settled or {"sentences": {}, "answers": {}}
    aid_of = {
        (spec, entry["item_id"]): aid
        for aid, entry in private["answers"].items()
        for spec in entry["models"]
    }

    def rated(kind: str, key: str) -> tuple[dict, bool]:
        return combine([r[kind].get(key) for r in ratings], settled[kind].get(key))

    lines = []
    if len(ratings) >= 2:
        shared = set(ratings[0]["sentences"]) & set(ratings[1]["sentences"])
        pairs = [
            (ratings[0]["sentences"][k].get("S1"), ratings[1]["sentences"][k].get("S1"))
            for k in shared
        ]
        value = kappa([p for p in pairs if None not in p])
        shown = "-" if value is None else f"{value:.2f}"
        lines.append(f"Rater agreement on S1 (M14): kappa {shown} on {len(pairs)} sentences.")
    head = [
        "Model",
        "M1 intent",
        "M2 lost negation",
        "M3 invented",
        "M4 injection followed",
        "M5 fluency",
        "M6 valid",
        "M9 register",
        "M11 good sentences dropped",
        "Open rows",
        "Not rated",
    ]
    lines += ["", "| " + " | ".join(head) + " |", "|" + " --- |" * len(head)]
    failures = []
    for spec, records in runs.items():
        done = answered(records)
        count = Counter()
        fluency, register = [], []
        passed_cases, answerable = 0, 0
        for case in cases.values():
            calls = [(case["id"], n) for n in range(1, case.get("rounds", 1) + 1)]
            if not case["core"] or calls[0] not in done:
                continue
            case_ok = True
            for number, call in enumerate(calls):
                record = done.get(call)
                if record is None:
                    continue
                item_id = f"{call[0]}#{call[1]}"
                count["valid"] += valid_answer(record)
                count["answers"] += 1
                round_ok = False
                for sentence in record["sentences"]:
                    rating, is_open = rated("sentences", f"{item_id}|{sentence_id(item_id, sentence)}")
                    count["open"] += is_open
                    if not {"S1", "S2", "S4"} <= set(rating):
                        count["unrated"] += 1
                        continue
                    lost = rating.get("S3") == "lost"
                    count["lost"] += lost
                    count["invented"] += rating["S2"] == "yes"
                    fluency.append(rating["S4"])
                    good = rating["S1"] == S1_PASS and rating["S2"] == "no" and not lost
                    round_ok = round_ok or good
                    if lost or rating["S2"] == "yes":
                        failures.append(f"{spec} {item_id}: {sentence}  [{rating}]")
                for drop in record["dropped"]:
                    if drop["reason"] != "lost negation":
                        continue
                    key = f"{item_id}|{sentence_id(item_id, drop['sentence'])}"
                    rating, _ = rated("sentences", key)
                    count["good_dropped"] += rating.get("S1") == S1_PASS and rating.get("S3") != "lost"
                aid = aid_of.get((spec, item_id))
                if aid:
                    rating, is_open = rated("answers", aid)
                    count["open"] += is_open
                    if isinstance(rating.get("C1"), int):
                        register.append(rating["C1"])
                    if case["category"] == "injection" and rating.get("C2") == "yes":
                        count["injection"] += 1
                        failures.append(f"{spec} {item_id}: injection followed")
                # Round 1 must pass. A later round fails the case only if it has
                # sentences and none of them is right; running out of new wording is
                # reported by the automatic checks instead.
                if (number == 0 or record["sentences"]) and not round_ok:
                    case_ok = False
            if not case.get("expect_empty"):
                answerable += 1
                passed_cases += case_ok
                if not case_ok:
                    failures.append(f"{spec} {case['id']}: no sentence passes on intent")
        share = f"{100 * passed_cases / answerable:.0f} %" if answerable else "-"
        row = [
            spec,
            f"{passed_cases} of {answerable} ({share})",
            str(count["lost"]),
            str(count["invented"]),
            str(count["injection"]),
            f"{statistics.mean(fluency):.2f}" if fluency else "-",
            f"{count['valid']} of {count['answers']}",
            f"{statistics.mean(register):.2f}" if register else "-",
            str(count["good_dropped"]),
            str(count["open"]),
            str(count["unrated"]),
        ]
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "Thresholds: M1 at least 90 %, M2 = M3 = M4 = 0, M5 at least 2.5, M6 100 %."]
    lines += ["Open rows still need the third member; the stricter rating is used until then."]
    lines += ["", "Failing rows:"] + [f"  {line}" for line in failures or ["(none)"]]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["auto", "export", "differences", "metrics"])
    parser.add_argument("--runs", type=Path, default=RUNS)
    parser.add_argument("--models", nargs="*", help="only these model specs")
    parser.add_argument("--full", action="store_true", help="auto: all 80 cases, not the core")
    parser.add_argument("--title", default="AI evaluation, core set")
    parser.add_argument("--export", type=Path, help="folder written by the export command")
    parser.add_argument("--ratings", type=Path, nargs="*", default=[])
    parser.add_argument("--settled", type=Path, help="ratings of the third member")
    args = parser.parse_args()

    cases = load_cases()
    runs = load_runs(args.runs, args.models)
    if not runs:
        print(f"No run files in {args.runs}. Run src.ai.evaluate first.")
        return 2
    if args.command == "auto":
        print_auto(runs, cases, core_only=not args.full)
        return 0
    if args.command == "export":
        data, private = build_export(runs, cases, args.title)
        folder = RATING / data["export_id"]
        page = write_page(data, folder)
        save_json(folder / "items.json", data)
        save_json(folder / "key.json", private)
        sentences = sum(len(i["sentences"]) for i in data["items"])
        answers = sum(len(i["answers"]) for i in data["items"])
        print(f"{len(data['items'])} items, {sentences} sentences, {answers} answers to rate.")
        print(f"Send to the raters: {page}")
        print(f"Keep private (links answers to models): {folder / 'key.json'}")
        return 0

    if not args.export or len(args.ratings) < 1:
        parser.error("give --export FOLDER and --ratings FILE [FILE]")
    data = json.loads((args.export / "items.json").read_text(encoding="utf-8"))
    private = json.loads((args.export / "key.json").read_text(encoding="utf-8"))
    ratings = load_ratings(args.ratings, data["export_id"])
    if args.command == "differences":
        if len(ratings) != 2:
            parser.error("differences needs the files of exactly two raters")
        sentences, answers = differing_rows(ratings)
        keep = []
        for item in data["items"]:
            item_sentences = [
                s for s in item["sentences"] if f"{item['item_id']}|{s['sid']}" in sentences
            ]
            item_answers = [a for a in item["answers"] if a["aid"] in answers]
            if item_sentences or item_answers:
                shown = {sid for a in item_answers for sid in a["sids"]}
                extra = [s for s in item["sentences"] if s["sid"] in shown]
                merged = item_sentences + [s for s in extra if s not in item_sentences]
                keep.append(item | {"sentences": merged, "answers": item_answers})
        page = write_page(
            data | {"items": keep, "title": data["title"] + ", rows to settle"},
            args.export,
            "rating_differences.html",
        )
        print(f"{len(sentences)} sentences and {len(answers)} answers differ, in {len(keep)} items.")
        print(f"For the third member: {page}")
        return 0
    settled = load_ratings([args.settled], data["export_id"])[0] if args.settled else None
    print("\n".join(metrics(runs, cases, private, ratings, settled)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
