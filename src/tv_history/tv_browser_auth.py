"""Get a chart token from a dedicated Chrome profile."""

import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from websocket import WebSocketConnectionClosedException, WebSocketTimeoutException, create_connection

from .tv_auth import token_expiry


DEFAULT_CHROME = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"
CHART = "https://www.tradingview.com/chart/?symbol=RUS%3AMX1%21"


def chart_token(frame):
    for part in frame.split("~m~") if isinstance(frame, str) else ():
        try:
            message = json.loads(part)
            if not isinstance(message, dict) or message.get("m") != "set_auth_token":
                continue
            token, = message["p"]
            if not isinstance(token, str) or not token.strip() or token == "unauthorized_user_token":
                continue
            expiry = token_expiry(token)
            if expiry is None or expiry.timestamp() > time.time():
                return token, expiry
        except (ValueError, TypeError, KeyError):
            continue
    return None


def wait_for_tab(port_file, previous_stamp, process, stop):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and not stop.is_set():
        if process.poll() is not None:
            break
        try:
            if port_file.stat().st_mtime_ns != previous_stamp:
                port = int(port_file.read_text(encoding="ascii").splitlines()[0])
                with urlopen(f"http://127.0.0.1:{port}/json/list", timeout=1) as response:
                    for tab in json.load(response):
                        if tab.get("type") == "page" and tab.get("url") == "about:blank":
                            return tab["webSocketDebuggerUrl"]
        except (OSError, ValueError, IndexError):
            pass
        stop.wait(0.25)
    raise RuntimeError("Chrome did not expose the new probe tab.")


def capture_from_tab(debug_url, timeout, stop):
    socket = create_connection(debug_url, timeout=1, suppress_origin=True)
    tradingview_sockets = set()
    try:
        socket.send(json.dumps({"id": 1, "method": "Network.enable"}))
        socket.send(json.dumps({"id": 2, "method": "Page.navigate", "params": {"url": CHART}}))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not stop.is_set():
            try:
                message = json.loads(socket.recv())
            except WebSocketTimeoutException:
                continue
            method = message.get("method")
            params = message.get("params", {})
            if method == "Network.webSocketCreated":
                url = urlsplit(params["url"])
                if url.scheme == "wss" and url.hostname and url.hostname.endswith(".tradingview.com"):
                    tradingview_sockets.add(params["requestId"])
            if method == "Network.webSocketFrameSent" and params["requestId"] in tradingview_sockets:
                captured = chart_token(params["response"]["payloadData"])
                if captured:
                    return captured
        return None
    finally:
        try:
            socket.send(json.dumps({"id": 3, "method": "Browser.close"}))
        except (OSError, WebSocketConnectionClosedException):
            pass
        finally:
            socket.close()


def capture_chart_token(chrome, profile, stop, *, timeout=45, headless=True):
    if stop.is_set():
        return None
    port_file = profile / "DevToolsActivePort"
    try:
        previous_stamp = port_file.stat().st_mtime_ns
    except FileNotFoundError:
        previous_stamp = None
    args = [
        str(chrome), f"--user-data-dir={profile}", "--remote-debugging-port=0",
        "--no-first-run", "--new-window", "about:blank",
    ]
    if headless:
        args.insert(1, "--headless=new")
    with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
        try:
            return capture_from_tab(wait_for_tab(port_file, previous_stamp, process, stop), timeout, stop)
        finally:
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.terminate()
