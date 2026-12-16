"""Run the actual browser flow. Default: isolated SQLite and MockProvider only."""

import argparse
import csv
import getpass
import json
import math
import os
import platform
import secrets
import socket
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from scripts.latency_metrics import summarize

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def mock_server():
    """No existing database or dotenv settings are used for this server."""
    import uvicorn
    from alembic import command
    from alembic.config import Config

    from app.config import Settings
    from app.main import create_app
    from app.providers.mock import MockProvider
    from app.services.auth import create_user

    with tempfile.TemporaryDirectory(prefix="26B-p95-db-") as temp:
        database_url = "sqlite:///" + (Path(temp) / "latency.db").as_posix()
        previous = os.environ.get("DATABASE_URL")
        os.environ["DATABASE_URL"] = database_url
        try:
            cfg = Config(str(ROOT / "alembic.ini"))
            cfg.set_main_option("script_location", str(ROOT / "migrations"))
            command.upgrade(cfg, "head")
        finally:
            if previous is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = previous
        app = create_app(Settings(database_url=database_url, auth_cookie_secure=False,
                                  _env_file=None), MockProvider())
        email, password = "latency@example.test", secrets.token_urlsafe(24)
        create_user(email, password, app.state.sessions)
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("The isolated mock server could not start.")
                time.sleep(0.01)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}", email, password, app
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            sock.close()
            app.state.engine.dispose()


def check_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path not in {"", "/"}):
        raise ValueError("Use an app origin without credentials, path, query or fragment.")
    if parsed.scheme == "http" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use HTTPS for an external app.")
    return value.rstrip("/")


def allow_run(provider, requests, allow_model_calls, max_model_requests):
    if provider != "mock" and (not allow_model_calls or max_model_requests is None
                               or requests > max_model_requests):
        raise ValueError("A non-mock provider needs --allow-model-calls and an explicit "
                         "--max-model-requests covering all generation requests (cold included).")


def run_browser(base_url, email, password, args, *, app=None):
    from playwright.sync_api import TimeoutError as BrowserTimeout
    from playwright.sync_api import sync_playwright

    samples = []
    with sync_playwright() as driver:
        options = {"headless": not args.headed}
        if args.browser_executable:
            options["executable_path"] = args.browser_executable
        browser = driver.chromium.launch(**options)
        try:
            context = browser.new_context(viewport={"width": 1440, "height": 1100})
            health = context.request.get(base_url + "/health", timeout=5000)
            if health.status != 200:
                raise RuntimeError("Health check failed before any generation.")
            provider = health.json().get("provider")
            if not isinstance(provider, str) or not provider:
                raise RuntimeError("Health check did not identify a provider.")
            allow_run(provider, args.requests, args.allow_model_calls, args.max_model_requests)
            if context.request.get(base_url + "/ready", timeout=5000).status != 200:
                raise RuntimeError("Readiness check failed before any generation.")
            page = context.new_page()
            page.set_default_timeout(10_000)
            page.add_init_script(path=str(Path(__file__).with_name("latency_probe.js")))
            page.goto(base_url + "/")
            page.locator("#email").fill(email)
            page.locator("#password").fill(password)
            page.locator("#login-btn").click()
            page.wait_for_url(base_url + "/app")
            page.wait_for_function("typeof csrfToken === 'string'")
            page.locator("#close-modal-btn").click() if page.locator(
                "#close-modal-btn").is_visible() else None
            for index in range(args.requests):
                if index:
                    page.locator("#back-to-context").click()
                page.locator("#scene").fill("A cafe")
                page.locator("#intent").fill("I want water" if index % 2 == 0 else "I want coffee")
                # Inputs and login are outside the timed interval. No Confirm/Reject is clicked.
                page.locator("#generate").click()
                try:
                    page.wait_for_function("window.__latencyProbe.sample?.done === true",
                                           timeout=args.timeout_seconds * 1000)
                    raw = page.evaluate("window.__latencyProbe.sample")
                    sample = {key: raw.get(key) for key in (
                        "elapsed_ms", "outcome", "http_status", "provider", "request_id",
                        "suggestion_count", "result_visible", "requests", "error_code")}
                except BrowserTimeout:
                    raw = page.evaluate("window.__latencyProbe.sample") or {}
                    sample = {"elapsed_ms": None, "outcome": "timeout_or_ui_stall",
                              "http_status": raw.get("http_status"),
                              "provider": raw.get("provider"), "requests": raw.get("requests", 0),
                              "request_id": raw.get("request_id"), "suggestion_count": None,
                              "result_visible": False, "error_code": None}
                    # The true completion is unknown; never treat the timeout as an exact duration.
                    sample["waited_at_least_ms"] = args.timeout_seconds * 1000
                sample.update(index=index + 1, cold=index == 0, server_latency_ms=None)
                if sample["outcome"] == "success" and (
                    sample["requests"] != 1 or sample["provider"] != provider
                ):
                    sample["outcome"] = "unexpected_provider_or_duplicate_request"
                if app is not None and sample.get("request_id"):
                    from app.models import GenerationRequest
                    with app.state.sessions() as db:
                        row = db.get(GenerationRequest, sample["request_id"])
                        sample["server_latency_ms"] = row.latency_ms if row else None
                samples.append(sample)
                print(f"Request {index + 1}/{args.requests}: {sample['outcome']}", flush=True)
                # Do not silently repeat failures, consume another quota unit or overlap an old request.
                if (sample["outcome"] != "success" or sample["requests"] != 1
                        or sample["provider"] != provider):
                    break
            metadata = {
                "recorded_at_utc": datetime.now(UTC).isoformat(),
                "mode": "isolated_mock" if app is not None else "external_app",
                "code_reference": args.commit or "not supplied; no Git commands were run",
                "browser": f"Chromium {browser.version}", "headed": args.headed,
                "platform": platform.platform(),
                "network": args.network or ("local loopback" if app is not None else "not recorded"),
                "location": args.location, "proxy": args.proxy,
                "configured_provider": provider, "requested_total": args.requests,
                "recorded_total": len(samples), "stopped_early": len(samples) < args.requests,
                "cold_definition": "first generation in a fresh authenticated browser context; "
                                   "not necessarily a cold server or vendor",
                "measurement": "browser performance.now(); no screenshots, trace, tokens or text saved",
                "server_latency_ms_available": app is not None,
            }
            return summarize(samples, metadata)
        finally:
            browser.close()


def write_report(report, directory):
    directory.mkdir(parents=True, exist_ok=False)
    (directory / "latency.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    fields = ["index", "cold", "outcome", "http_status", "elapsed_ms", "waited_at_least_ms",
              "server_latency_ms", "provider", "request_id", "suggestion_count", "result_visible",
              "requests", "error_code"]
    with (directory / "samples.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(report["samples"])
    stats = report["warm_success_ms"]
    def display(value):
        return "not available" if value is None else f"{value:.2f} ms"
    text = ["# Browser latency smoke report", "", "SRS verdict: **NOT ASSESSED**.", "",
            "This run does not verify real AI latency or the representative evaluation dataset.", "",
            f"Mode: {report['metadata']['mode']}; provider: "
            f"{report['metadata']['configured_provider']}.", "",
            f"Warm attempts: {report['warm_attempts']}; successes: {stats['n']}; "
            f"failures: {report['warm_failures']}.", "",
            f"p50: {display(stats['p50'])}; p95: {display(stats['p95'])}; "
            f"maximum: {display(stats['max'])}.", "",
            "First generation is reported separately in latency.json. Timeouts are censored, "
            "not successful responses. A low successful-response p95 does not cancel errors.", "",
            "DB latency_ms excludes the full browser/network/storage path and is not end-to-end p95.",
            "", "All requests are sequential. No automatic retries or speech are performed.", ""]
    (directory / "report.md").write_text("\n".join(text), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=30, help="Total including one cold generation")
    parser.add_argument("--base-url", help="Optional existing test app; defaults to an isolated mock")
    parser.add_argument("--email", help="Test account for --base-url; password is prompted")
    parser.add_argument("--allow-model-calls", action="store_true")
    parser.add_argument("--max-model-requests", type=int)
    parser.add_argument("--timeout-seconds", type=float, default=30)
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--browser-executable", help="Optional existing Chrome/Chromium executable")
    parser.add_argument("--commit", help="Code reference supplied by the operator; never inferred")
    parser.add_argument("--network", help="Network type and connection details, without secrets")
    parser.add_argument("--location", default="not recorded")
    parser.add_argument("--proxy", default="not recorded")
    parser.add_argument("--output", type=Path, help="A new report directory; never overwritten")
    args = parser.parse_args(argv)
    if args.requests < 1 or args.requests > 10_000:
        parser.error("--requests must be between 1 and 10000.")
    if not math.isfinite(args.timeout_seconds) or args.timeout_seconds <= 0:
        parser.error("--timeout-seconds must be finite and positive.")
    if args.base_url and not args.email:
        parser.error("--base-url requires a dedicated --email test account.")
    if not args.base_url and args.allow_model_calls:
        parser.error("The isolated mode always uses MockProvider; omit --allow-model-calls.")
    output = args.output or (Path.home() / "Downloads" / "26B-latency" /
                            datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ"))
    if output.exists():
        parser.error("The output directory already exists; choose a new one.")
    try:
        if args.base_url:
            url = check_url(args.base_url)
            password = getpass.getpass("Test account password (not saved): ")
            setup = nullcontext((url, args.email, password, None))
        else:
            setup = mock_server()
        with setup as (url, email, password, app):
            report = run_browser(url, email, password, args, app=app)
        write_report(report, output)
    except ValueError as exc:
        print(f"Configuration error: {exc}")
        return 2
    except ModuleNotFoundError:
        print("Install requirements-performance.txt in this Python environment first.")
        return 2
    except Exception:
        # Playwright exceptions may echo page state; do not dump credentials or response text.
        print("Run could not finish. Check browser installation (python -m playwright install "
              "chromium), login and readiness. No successful p95 is claimed.")
        return 2
    print(f"Reports: {output}")
    print("SRS verdict: NOT_ASSESSED. Mock and cafe smoke timings are not real AI evidence.")
    return 0 if all(s["outcome"] == "success" and s["requests"] == 1
                    for s in report["samples"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
