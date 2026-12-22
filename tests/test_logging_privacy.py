import io
import logging
import socket
import threading
import time
import urllib.request

import pytest
import uvicorn

from app.logging_privacy import (
    ACCESS_FORMAT,
    AccessLogPrivacyFilter,
    install_access_log_privacy,
)


@pytest.mark.parametrize(
    "target",
    [
        "/api/lexicon?query=private-place",
        "/api/lexicon?query=%E7%A7%81%E5%AF%86",
        "/api/lexicon?query=a?password=secret",
        "/health?token=secret",
        "/ready",
    ],
)
def test_access_records_keep_method_path_status_but_no_query(target):
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        ACCESS_FORMAT,
        ("127.0.0.1:1234", "GET", target, "1.1", 200),
        None,
    )
    assert AccessLogPrivacyFilter().filter(record)
    message = record.getMessage()
    assert '"GET ' + target.split("?")[0] + ' HTTP/1.1" 200' in message
    assert "?" not in message
    assert "private-place" not in message and "secret" not in message


@pytest.mark.parametrize(
    "message,args",
    [
        ("GET /api/lexicon?query=private-place", ()),
        ("request %s", ("/api/lexicon?query=private-place",)),
        ("request %(url)s", ({"url": "/api/lexicon?query=private-place"},)),
    ],
)
def test_unknown_access_formats_fail_closed(message, args):
    record = logging.LogRecord("uvicorn.access", 20, __file__, 1, message, args, None)
    record.exc_text = "private-place"
    record.stack_info = "private-place"
    AccessLogPrivacyFilter().filter(record)
    assert "private-place" not in record.getMessage()
    assert record.exc_text is record.exc_info is record.stack_info is None


def test_installation_is_idempotent_and_preserves_other_filters():
    logger = logging.getLogger("uvicorn.access")
    before = logger.filters[:]
    unrelated = logging.Filter()
    logger.addFilter(unrelated)
    try:
        install_access_log_privacy()
        install_access_log_privacy()
        assert unrelated in logger.filters
        assert (
            sum(
                getattr(f, "privacy_filter_marker", "") == "outliers-access-query-v1"
                for f in logger.filters
            )
            == 1
        )
    finally:
        logger.filters[:] = before


def test_real_uvicorn_request_does_not_log_the_lexicon_query(application):
    """Exercise the installed Uvicorn version and its real HTTP access record."""
    output = io.StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("uvicorn.access")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(application, log_config=None, lifespan="on"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    try:
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(0.01)
        assert server.started
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(
            f"http://127.0.0.1:{port}/api/lexicon?query=super-private-place",
            timeout=3,
        ) as response:
            assert response.status == 200
            response.read()
        handler.flush()
        text = output.getvalue()
        assert 'GET /api/lexicon HTTP/1.1" 200' in text
        assert "super-private-place" not in text and "query=" not in text
    finally:
        server.should_exit = True
        if thread.is_alive():
            thread.join(timeout=5)
        sock.close()
        logger.removeHandler(handler)
        logger.setLevel(old_level)
    assert not thread.is_alive()
