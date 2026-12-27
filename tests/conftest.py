"""Offline by default. Fresh public reads are separate, explicit commands."""

import pytest

from scanpair import volumes
from scanpair.pair import demo


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Unexpected network request from an offline test")

    monkeypatch.setattr(volumes, "_session", unexpected_request)


@pytest.fixture(scope="session")
def example():
    return demo()
