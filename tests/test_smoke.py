"""Smoke tests for package installation and metadata."""

import pymutroute


def test_version_defined() -> None:
    assert isinstance(pymutroute.__version__, str)
    assert pymutroute.__version__ != ""
