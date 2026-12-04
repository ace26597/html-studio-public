"""What stands in front of the studio in the real-browser run: the gate and the tunnel in one.

The browser uses it as its proxy, so `studio.app.test` and `p<port>-studio.app.test` need no DNS.
- The studio's own name is behind the gate: without the gate's cookie the answer is a sign-in screen
  that refuses to be framed; with it the request goes on with the gate's signed token.
- A page's name is passed straight on, with no token: the gate is not in front of pages.
Every request goes on with a forwarding header, as a tunnel on this machine sends it.
"""
import asyncio
import re
import sys
import time
from urllib.parse import parse_qs, urlsplit

import h11
import httpx
import jwt

import ssl

LISTEN, STUDIO_PORT, KEY = int(sys.argv[1]), int(sys.argv[2]), open(sys.argv[3], "rb").read()
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
TLS.load_cert_chain(sys.argv[4], sys.argv[5])
STUDIO, PAGE = "studio.app.test", re.compile(r"p(\d{1,5})-studio\.app\.test")
AUD, ISSUER = "test-aud", "https://gate.app.test"
DROP_UP = {"proxy-connection", "connection", "keep-alive", "transfer-encoding", "content-length", "cf-access-jwt-assertion",
           "x-forwarded-for", "x-forwarded-proto", "host"}
DROP_DOWN = {"connection", "keep-alive", "transfer-encoding"}
GATE_SCREEN = b"<!doctype html><title>Gate</title><h1 id='gate'>GATE SIGN-IN SCREEN</h1>"
tokens: dict[str, tuple[str, float]] = {}
# A jar that keeps nothing: a cookie the studio sets is the browser's to keep, never this stand-in's
# (it would send one browser's cookie with every later request, from anyone).
from http.cookiejar import CookieJar, DefaultCookiePolicy
client = httpx.AsyncClient(timeout=httpx.Timeout(None, connect=5.0), follow_redirects=False, trust_env=False,
                           cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])))


def token_for(email: str) -> str:
    kept = tokens.get(email)
    if not kept or kept[1] - time.time() < 300:
        ends = time.time() + 3600
        kept = (jwt.encode({"aud": [AUD], "iss": ISSUER, "exp": int(ends), "email": email}, KEY, algorithm="RS256",
                           headers={"kid": "k1"}), ends)
        tokens[email] = kept
    return kept[0]


def gate_cookie(headers: dict) -> str | None:
    for part in headers.get("cookie", "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == "gate":
            return value
    return None


async def send(conn, writer, event):
    data = conn.send(event)
    if data:
        writer.write(data)
        await writer.drain()


async def simple(conn, writer, status: int, body: bytes, headers: list):
    await send(conn, writer, h11.Response(status_code=status, headers=[("content-length", str(len(body))), *headers]))
    await send(conn, writer, h11.Data(data=body))
    await send(conn, writer, h11.EndOfMessage())


async def respond(conn, writer, request, body: bytes, secure: bool):
    target = request.target.decode("latin-1")
    headers = {name.decode("latin-1").lower(): value.decode("latin-1") for name, value in request.headers}
    method = request.method.decode()
    if not secure:      # as the real door does: plain http is only ever sent on to https
        return await simple(conn, writer, 301, b"", [("location", "https://" + headers.get("host", "") + (
            urlsplit(target).path if target.startswith("http://") else target))])
    if target.startswith("http://"):
        parts = urlsplit(target)
        host, path = parts.netloc, (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    else:
        host, path = headers.get("host", ""), target
    name = host.split(":")[0].lower()
    forward = [(k, v) for k, v in ((n.decode("latin-1"), v.decode("latin-1")) for n, v in request.headers)
               if k.lower() not in DROP_UP]
    forward += [("host", host), ("x-forwarded-for", "203.0.113.9"), ("x-forwarded-proto", "https" if secure else "http")]
    page = PAGE.fullmatch(name)
    if name == STUDIO:
        port = STUDIO_PORT
        if path.startswith("/__gate/sign-in"):
            email = (parse_qs(urlsplit(path).query).get("email") or [""])[0]
            return await simple(conn, writer, 302, b"", [("location", "/"), ("cache-control", "no-store"),
                                                          ("set-cookie", f"gate={email}; Path=/; HttpOnly; SameSite=Lax; Secure")])
        email = gate_cookie(headers)
        if not email:       # not signed in at the gate: its own screen, which no frame may show
            print(f"GATE-SCREEN {name}{path}", flush=True)
            return await simple(conn, writer, 200, GATE_SCREEN, [("content-type", "text/html"), ("x-frame-options", "DENY"),
                                                                 ("cache-control", "no-store")])
        forward.append(("cf-access-jwt-assertion", token_for(email)))
    elif page:
        port = int(page.group(1))       # no gate in front of a page: nothing is added, nothing is asked
    else:
        return await simple(conn, writer, 404, b"no such name", [("content-type", "text/plain")])
    try:
        async with client.stream(method, f"http://127.0.0.1:{port}{path}", headers=forward, content=body or None) as up:
            print(f"{up.status_code} {method} {name}{path.split('ticket=')[0]}"
                  f"{'  [sent a pass]' if 'studio2_page=' in headers.get('cookie', '') else ''}", flush=True)
            await send(conn, writer, h11.Response(status_code=up.status_code, headers=[
                (k, v) for k, v in up.headers.multi_items() if k.lower() not in DROP_DOWN]))
            async for piece in up.aiter_raw():
                await send(conn, writer, h11.Data(data=piece))
            await send(conn, writer, h11.EndOfMessage())
    except httpx.HTTPError as exc:
        if conn.our_state is h11.SEND_RESPONSE:
            await simple(conn, writer, 502, str(exc).encode(), [("content-type", "text/plain")])
        else:
            raise


async def handle(reader, writer):
    conn, secure = h11.Connection(h11.SERVER), False
    try:
        first = await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
        return writer.close()
    if first.startswith(b"CONNECT "):
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        try:
            await writer.start_tls(TLS)
        except (ssl.SSLError, ConnectionError, OSError):
            return writer.close()
        secure = True
    else:
        conn.receive_data(first)

    async def next_event():
        while True:
            event = conn.next_event()
            if event is h11.NEED_DATA:
                conn.receive_data(await reader.read(65536))
                continue
            return event

    try:
        while True:
            event = await next_event()
            if not isinstance(event, h11.Request):
                break
            body = b""
            while True:
                more = await next_event()
                if isinstance(more, h11.Data):
                    body += more.data
                elif isinstance(more, h11.EndOfMessage):
                    break
                else:
                    return
            await respond(conn, writer, event, body, secure)
            if conn.our_state is not h11.DONE or conn.their_state is not h11.DONE:
                break
            conn.start_next_cycle()
    except (h11.ProtocolError, ConnectionError, asyncio.IncompleteReadError, ssl.SSLError, OSError):
        pass
    finally:
        writer.close()


async def main():
    server = await asyncio.start_server(handle, "127.0.0.1", LISTEN)
    async with server:
        await server.serve_forever()


asyncio.run(main())
