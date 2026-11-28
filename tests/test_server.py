from tv_history.server import mcp


def test_asset_bars_exposes_and_forwards_optional_start_timestamp(monkeypatch):
    import asyncio
    from tv_history import server

    class Bars:
        def get_bars(self, *args):
            assert args == ("ICEEUR:BRN1!", "1h", None, 100, None, False,
                            None, None, "2000-01-01T00:00:00Z")
            return {"bars": []}

    async def metadata(*args):
        pass

    monkeypatch.setattr(server, "bars_service", Bars())
    monkeypatch.setattr(server, "add_provider_metadata", metadata)

    async def check():
        tool = next(tool for tool in await mcp.list_tools() if tool.name == "asset_bars")
        assert "start_timestamp" in tool.inputSchema["properties"]
        assert "start_timestamp" not in tool.inputSchema["required"]
        response = await server.asset_bars("ICEEUR:BRN1!",
                                          start_timestamp="2000-01-01T00:00:00Z")
        assert response.structuredContent == {"bars": []}

    asyncio.run(check())


def test_import_does_not_initialize_or_download_production_history():
    from tv_history import server
    assert server.synchronizer is None


def test_busy_port_fails_before_cache_refresh(monkeypatch, capsys):
    import socket
    import pytest
    from tv_history import server
    calls = []
    monkeypatch.setattr(server, "HistorySynchronizer", lambda *a, **kw: calls.append(kw))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        monkeypatch.setattr("sys.argv", ["tv-history-mcp", "streamable-http", "--host", "127.0.0.1", "--port", str(port)])
        with pytest.raises(SystemExit) as exc:
            server.main()
        assert exc.value.code == 2
    assert calls == []
    assert "No history refresh was started" in capsys.readouterr().err


def test_free_port_probe_releases_socket():
    import socket
    from tv_history.server import check_listen_address
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    check_listen_address("127.0.0.1", port)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", port))


def test_http_ctrl_c_exits_cleanly(monkeypatch):
    from dataclasses import replace
    from tv_history import server

    monkeypatch.setattr(server, "settings", replace(server.settings, token_refresh_enabled=False))
    monkeypatch.setattr("sys.argv", ["tv-history-mcp", "streamable-http",
                                    "--host", "127.0.0.1", "--port", "8010"])
    monkeypatch.setattr(server, "check_listen_address", lambda *_: None)
    for name in ("HistorySynchronizer", "AssetAnalysisService",
                 "AssetBarsService", "AssetChartService"):
        monkeypatch.setattr(server, name, lambda *args, **kwargs: object())
    for name in ("synchronizer", "service", "bars_service", "chart_service"):
        monkeypatch.setattr(server, name, None)

    def interrupted_run(host, port):
        assert (host, port) == ("127.0.0.1", 8010)
        raise KeyboardInterrupt

    monkeypatch.setattr(server, "run_http", interrupted_run)

    assert server.main() is None


def test_http_runner_bounds_connection_drain(monkeypatch):
    import asyncio
    import sys

    import uvicorn
    from tv_history.server import run_http

    app = object()
    monkeypatch.setattr(mcp, "streamable_http_app", lambda: app)

    class TestServer:
        def __init__(self, config):
            assert config.app is app
            assert (config.host, config.port) == ("127.0.0.1", 8010)
            assert config.timeout_graceful_shutdown == 5

        async def serve(self):
            if sys.platform == "win32":
                assert isinstance(asyncio.get_running_loop(), asyncio.SelectorEventLoop)

    monkeypatch.setattr(uvicorn, "Server", TestServer)
    run_http("127.0.0.1", 8010)


def test_transport_security_uses_requested_host_allowlist() -> None:
    configured = mcp.settings.transport_security

    assert configured.enable_dns_rebinding_protection is True
    assert configured.allowed_hosts == [
        "100.123.186.70:*",
        "localhost:*",
        "127.0.0.1:*",
    ]
