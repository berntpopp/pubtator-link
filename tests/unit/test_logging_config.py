"""Tests for pubtator_link.logging_config."""

from __future__ import annotations

import logging
import sys

import pytest
import structlog

from pubtator_link.logging_config import configure_logging


def test_logging_routes_to_stderr_not_stdout(capsys: pytest.CaptureFixture[str]) -> None:
    """Configured stdlib StreamHandler and structlog must write to sys.stderr, not sys.stdout."""
    root = logging.getLogger()
    saved_handlers = root.handlers[:]
    saved_level = root.level
    for handler in root.handlers[:]:
        root.removeHandler(handler)
    try:
        logger = configure_logging()
        stream_handlers = [h for h in root.handlers if isinstance(h, logging.StreamHandler)]
        assert stream_handlers
        assert all(h.stream is sys.stderr for h in stream_handlers)
        assert all(h.stream is not sys.stdout for h in stream_handlers)

        logging.getLogger("pubtator_link.test_stderr").info("stdlib-stderr-check")
        logger.info("structlog-stderr-check")
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "stdlib-stderr-check" in captured.err
        assert "structlog-stderr-check" in captured.err
    finally:
        for handler in root.handlers[:]:
            root.removeHandler(handler)
        for handler in saved_handlers:
            root.addHandler(handler)
        root.setLevel(saved_level)
        structlog.reset_defaults()
        structlog.contextvars.clear_contextvars()
