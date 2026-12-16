"""Latency statistics; no network, application imports or model calls."""

import math
from collections import Counter


def percentile(values, percent):
    """Use nearest rank: sorted_values[ceil(n * percent / 100) - 1]."""
    if not 0 < percent <= 100:
        raise ValueError("Percent must be in (0, 100].")
    ordered = sorted(values)
    if not ordered:
        return None
    if any(not math.isfinite(x) or x < 0 for x in ordered):
        raise ValueError("Durations must be finite and non-negative.")
    return ordered[math.ceil(len(ordered) * percent / 100) - 1]


def summarize(samples, metadata, *, target_ms=10_000):
    """Keep the first generation, errors and censored waits out of warm-success p95."""
    if not math.isfinite(target_ms) or target_ms <= 0:
        raise ValueError("Target must be finite and positive.")
    warm = [s for s in samples if not s["cold"]]
    successes = [s for s in warm if s["outcome"] == "success"]
    times = [s["elapsed_ms"] for s in successes]
    p95 = percentile(times, 95)
    failures = sum(s["outcome"] != "success" for s in warm)
    providers = sorted({s["provider"] for s in samples if s.get("provider")})
    # This cafe smoke run is not the representative AI evaluation or an SRS sign-off.
    return {
        "schema_version": 1,
        "metadata": metadata,
        "percentile_method": "nearest rank; ceil(n * p / 100)",
        "metric": "Generate click to visible results and the next rendering opportunity",
        "srs_verdict": "NOT_ASSESSED",
        "scope": "synthetic cafe smoke run; no photos, regeneration or speech",
        "providers_observed": providers,
        "cold_samples": [s for s in samples if s["cold"]],
        "warm_attempts": len(warm),
        "warm_successes": len(successes),
        "warm_failures": failures,
        "warm_error_rate": failures / len(warm) if warm else None,
        "warm_http_statuses": dict(Counter(str(s["http_status"]) for s in warm)),
        "warm_outcomes": dict(Counter(s["outcome"] for s in warm)),
        "warm_empty_responses": sum(s.get("suggestion_count") == 0 for s in successes),
        "warm_success_ms": {
            "n": len(times), "p50": percentile(times, 50),
            "p95": p95, "max": max(times) if times else None,
        },
        "target_ms": target_ms,
        "observed_timing_target_met": None if p95 is None else p95 <= target_ms,
        "successful_requests_over_target": sum(x > target_ms for x in times),
        "sample_warning": "Small exploratory sample." if len(times) < 100 else None,
        "fallback_attempts": None,
        "fallback_note": "Current API exposes no per-model attempt metadata.",
        "samples": samples,
    }
