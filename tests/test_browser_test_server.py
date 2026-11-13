"""Port allocation contracts for the local browser test server."""

import socket

import pytest

import conftest


def browser_socket_allocator():
    allocator = getattr(conftest, "_bind_browser_socket", None)
    assert callable(allocator), "Browser tests need a private-range socket allocator"
    return allocator


def test_browser_socket_avoids_unsafe_port_selected_by_os(monkeypatch):
    class SocketWithUnsafeDefault(socket.socket):
        def bind(self, address):
            self.os_selected_port = address[1] == 0
            return super().bind(address)

        def getsockname(self):
            host, port = super().getsockname()
            return host, 6666 if self.os_selected_port else port

    monkeypatch.setattr(conftest.socket, "socket", SocketWithUnsafeDefault)

    with browser_socket_allocator()() as sock:
        assert 49152 <= sock.getsockname()[1] <= 65535


def test_browser_socket_reserves_port_until_closed():
    with browser_socket_allocator()() as sock:
        host, port = sock.getsockname()
        assert host == "127.0.0.1"
        assert 49152 <= port <= 65535
        with socket.socket() as competitor:
            with pytest.raises(OSError):
                competitor.bind((host, port))

    assert sock.fileno() == -1


def test_browser_socket_retries_collision_and_closes_failed_sockets(monkeypatch):
    created = []

    class InitiallyBusySocket(socket.socket):
        def __init__(self):
            super().__init__()
            created.append(self)

        def bind(self, address):
            if len(created) <= 2:
                raise OSError("port already in use")
            return super().bind(address)

    monkeypatch.setattr(conftest.socket, "socket", InitiallyBusySocket)

    with browser_socket_allocator()() as sock:
        assert 49152 <= sock.getsockname()[1] <= 65535
        assert all(attempt.fileno() == -1 for attempt in created[:-1])

    assert all(attempt.fileno() == -1 for attempt in created)


def test_browser_socket_stops_after_bounded_collisions_without_leaking(monkeypatch):
    created = []

    class BusySocket(socket.socket):
        def __init__(self):
            super().__init__()
            created.append(self)

        def bind(self, address):
            raise OSError("port already in use")

    monkeypatch.setattr(conftest.socket, "socket", BusySocket)

    with pytest.raises(RuntimeError, match="browser"):
        browser_socket_allocator()()

    assert 0 < len(created) <= 100
    assert all(attempt.fileno() == -1 for attempt in created)
