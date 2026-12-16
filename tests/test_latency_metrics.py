import json
from argparse import Namespace

import pytest

from scripts.latency_metrics import percentile, summarize
from scripts.measure_latency import allow_run, check_url, main, write_report


def sample(value, *, cold=False, outcome="success", status=201):
    return {"index": 1, "cold": cold, "elapsed_ms": value, "outcome": outcome,
            "http_status": status, "provider": "mock", "requests": 1}


def test_percentiles_use_nearest_rank_and_include_slow_tail():
    assert percentile(list(range(1, 21)), 95) == 19
    assert percentile([1, 2, 1000], 95) == 1000
    assert percentile([], 95) is None


@pytest.mark.parametrize("value", [-1, float("nan"), float("inf")])
def test_invalid_measurement_is_rejected(value):
    with pytest.raises(ValueError):
        percentile([value], 95)


def test_cold_and_failures_are_reported_separately_and_mock_never_proves_srs():
    data = [sample(99999, cold=True), sample(10), sample(20),
            sample(1, outcome="http_error", status=503),
            sample(None, outcome="timeout_or_ui_stall", status=None)]
    report = summarize(data, {"mode": "isolated_mock", "configured_provider": "mock"})
    assert report["warm_success_ms"] == {"n": 2, "p50": 10, "p95": 20, "max": 20}
    assert report["warm_attempts"] == 4
    assert report["warm_failures"] == 2
    assert report["warm_error_rate"] == 0.5
    assert report["warm_http_statuses"]["503"] == 1
    assert report["srs_verdict"] == "NOT_ASSESSED"
    assert report["fallback_attempts"] is None


def test_no_successful_requests_does_not_make_up_zero_latency():
    report = summarize([sample(None, outcome="timeout_or_ui_stall")], {})
    assert report["warm_success_ms"]["p95"] is None
    assert report["observed_timing_target_met"] is None


def test_slow_success_is_not_silently_removed_as_an_outlier():
    report = summarize([sample(10001)], {})
    assert report["successful_requests_over_target"] == 1
    assert report["observed_timing_target_met"] is False


@pytest.mark.parametrize("url", ["https://user:pass@example.org", "http://example.org",
                                "https://example.org/app", "https://example.org?token=secret"])
def test_external_url_rejects_credentials_and_unsafe_shapes(url):
    with pytest.raises(ValueError):
        check_url(url)


def test_local_mock_and_https_origins_are_allowed():
    assert check_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert check_url("https://example.org") == "https://example.org"


@pytest.mark.parametrize("allowed,budget", [(False, 50), (True, None), (True, 1)])
def test_model_calls_require_an_explicit_sufficient_budget(allowed, budget):
    with pytest.raises(ValueError):
        allow_run("chain", 2, allowed, budget)


def test_mock_needs_no_quota_and_live_budget_has_no_hidden_warmup():
    allow_run("mock", 30, False, None)
    allow_run("chain", 2, True, 2)


def test_report_preserves_raw_samples_and_never_overwrites(tmp_path):
    report = summarize([sample(12)], {"mode": "isolated_mock", "configured_provider": "mock"})
    output = tmp_path / "new"
    write_report(report, output)
    assert json.loads((output / "latency.json").read_text())["samples"] == report["samples"]
    assert "NOT ASSESSED" in (output / "report.md").read_text()
    with pytest.raises(FileExistsError):
        write_report(report, output)


def test_default_cli_keeps_model_calls_disabled(monkeypatch, tmp_path):
    from contextlib import nullcontext

    seen = []
    monkeypatch.setattr("scripts.measure_latency.mock_server", lambda: nullcontext((
        "http://127.0.0.1:1", "test@example.test", "not-real", Namespace())))
    def fake_run(url, email, password, args, *, app):
        seen.append((args.allow_model_calls, args.requests, app))
        return summarize([sample(1, cold=True), sample(2)], {
            "mode": "isolated_mock", "configured_provider": "mock"})
    monkeypatch.setattr("scripts.measure_latency.run_browser", fake_run)
    assert main(["--requests", "2", "--output", str(tmp_path / "report")]) == 0
    assert seen[0][:2] == (False, 2)
