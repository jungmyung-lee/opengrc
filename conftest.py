"""Project-wide pytest setup.

Rule from the spec: CI (and tests in general) must never call Groq.
This fixture makes any attempt to reach a Groq host fail loudly, so a test
that forgets to mock the AI client is caught immediately.
"""

import socket

import pytest

_real_getaddrinfo = socket.getaddrinfo


@pytest.fixture(autouse=True)
def _block_groq(monkeypatch):
    def guarded(host, *args, **kwargs):
        if isinstance(host, str) and "groq" in host.lower():
            raise RuntimeError(
                f"Tests must not call Groq (tried to reach {host}). Mock the AI client instead."
            )
        return _real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", guarded)
