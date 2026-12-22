"""Remove URL queries from standard Uvicorn access records (INC-42)."""

import logging

ACCESS_FORMAT = '%s - "%s %s HTTP/%s" %d'


class AccessLogPrivacyFilter(logging.Filter):
    privacy_filter_marker = "outliers-access-query-v1"

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if (
            record.msg == ACCESS_FORMAT
            and isinstance(args, tuple)
            and len(args) == 5
            and isinstance(args[2], str)
        ):
            address, method, target, version, status = args
            path = target.partition("?")[0].partition("#")[0]
            record.args = (address, method, path, version, status)
        else:
            # Unknown formats must not accidentally print a preformatted URL.
            record.msg = "Access request (nonstandard details omitted)."
            record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def install_access_log_privacy() -> None:
    logger = logging.getLogger("uvicorn.access")
    if not any(
        getattr(item, "privacy_filter_marker", None) == AccessLogPrivacyFilter.privacy_filter_marker
        for item in logger.filters
    ):
        logger.addFilter(AccessLogPrivacyFilter())
