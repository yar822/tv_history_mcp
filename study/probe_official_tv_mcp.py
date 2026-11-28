"""Make one interactive, read-only request to TradingView's official MCP."""

import argparse
import asyncio
import json
import subprocess
import webbrowser
from urllib.parse import parse_qs, urlsplit

import httpx
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata


SERVER = "https://mcp.tradingview.com/mcp"


class MemoryStorage:
    tokens = None
    client_info = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.client_info

    async def set_client_info(self, client_info):
        self.client_info = client_info


async def probe(symbol, interval, count, browser=None):
    callback = asyncio.get_running_loop().create_future()

    async def receive_callback(reader, writer):
        try:
            line = (await asyncio.wait_for(reader.readline(), 5)).decode("ascii")
            method, target, _ = line.split()
            url = urlsplit(target)
            params = parse_qs(url.query)
            valid_path = method == "GET" and url.path == "/callback"
            if valid_path and not callback.done():
                if "code" in params and "state" in params:
                    callback.set_result((params["code"][0], params["state"][0]))
                elif "error" in params:
                    callback.set_exception(RuntimeError("TradingView authorization was declined or failed."))
            status = "200 OK" if valid_path else "404 Not Found"
            body = b"Return to the terminal to see the TradingView MCP result." if valid_path else b"Not found."
            writer.write(f"HTTP/1.1 {status}\r\nContent-Type: text/plain\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body)
            await writer.drain()
        except (TimeoutError, ValueError, OSError):
            pass
        finally:
            writer.close()

    async def open_browser(url):
        print("Opening TradingView authorization. Sign in and select Allow in the browser.", flush=True)
        if browser:
            subprocess.Popen([browser, url])
        elif not await asyncio.to_thread(webbrowser.open, url):
            raise RuntimeError("Could not open the default browser.")

    async def wait_for_callback():
        return await asyncio.wait_for(callback, 180)

    async def identify_client(request):
        # SDK-generated OAuth requests skip AsyncClient's default headers.
        request.headers.setdefault("User-Agent", "TVHistoryMCPStudy/1.0")

    async with await asyncio.start_server(receive_callback, "127.0.0.1", 0) as listener:
        port = listener.sockets[0].getsockname()[1]
        storage = MemoryStorage()
        auth = OAuthClientProvider(
            server_url=SERVER,
            client_metadata=OAuthClientMetadata(
                client_name="TV History MCP study",
                redirect_uris=[f"http://127.0.0.1:{port}/callback"],
                grant_types=["authorization_code", "refresh_token"],
                token_endpoint_auth_method="none",
                scope="mcp:read mcp:tools",
            ),
            storage=storage,
            redirect_handler=open_browser,
            callback_handler=wait_for_callback,
        )
        async with httpx.AsyncClient(auth=auth, timeout=30,
                                     event_hooks={"request": [identify_client]}) as http:
            async with streamable_http_client(SERVER, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as session:
                    init = await session.initialize()
                    tools = await session.list_tools()
                    result = await session.call_tool(
                        "get_ohlcv", {"symbol": symbol, "interval": interval, "count": count}
                    )
                    print(json.dumps({
                        "server": init.serverInfo.model_dump(exclude_none=True),
                        "tools": [tool.name for tool in tools.tools],
                        "access_token_ttl_seconds": storage.tokens.expires_in if storage.tokens else None,
                        "received_refresh_token": bool(storage.tokens and storage.tokens.refresh_token),
                        "result": result.model_dump(exclude_none=True),
                    }, indent=2, ensure_ascii=True))
                    return int(bool(result.isError))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="RUS:MX1!")
    parser.add_argument("--interval", default="1h")
    parser.add_argument("--count", type=int, choices=range(1, 11), default=3)
    parser.add_argument("--browser", help="Path to the browser executable")
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(probe(args.symbol, args.interval, args.count, args.browser)))
    except KeyboardInterrupt:
        raise SystemExit("Probe cancelled.") from None
