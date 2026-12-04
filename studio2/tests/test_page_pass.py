"""One sign-in for the studio and every page (CONTRACT.md): the studio vouches for a signed-in
person at its pages' own addresses, so the gate stands in front of the studio's address only."""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import hmac
import json
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import httpx
import pytest

from studio2_server import access
from studio2_server.access import (COOKIE, ENTER_PATH, PASS_PATH, PagePass, check_page_pass, safe_path, state_mark,
                                   token_for)
from studio2_server.api import create_app
from studio2_server.preview import PreviewApp
from studio2_server.session import NOT_THE_APPS, parse_cookies, sets_studios_own, without_access_cookie

from test_gate import AUD, GATE_JWK, KEY, KEYS_URL, token

STUDIO = "https://studio.example.com"
OWNER, GUEST = "owner@example.com", "guest@example.com"
PAGES = {None: "p{port}-studio.example.com", 8403: "site-studio.example.com"}
PASS, STATE = "__Host-studio2_page", "__Host-studio2_state"       # their names over https
HTML = {"Accept": "text/html,*/*"}


def settings_for(settings, **more):
    return dataclasses.replace(
        settings, access_key=KEY, shared=True, names=("studio.example.com",), owners=(OWNER,),
        gate=(KEYS_URL, (AUD,), "Cf-Access-Jwt-Assertion", None), page_hosts=dict(PAGES), **more)


async def started(settings):
    application = create_app(settings)
    application.state.studio.gate.fetch = lambda url: {"keys": [GATE_JWK]}
    await application.state.studio.start()
    return application


@pytest.fixture
async def vouching(settings):
    application = await started(settings_for(settings, page_pass=STUDIO))
    yield application
    await application.state.studio.stop()


def at_the_studio(app, email: str | None = GUEST, **claims):
    """A browser at the studio's own address, behind the gate (signed in as `email`, or not at all)."""
    headers = {"X-Forwarded-For": "203.0.113.5"}
    if email is not None:
        headers["Cf-Access-Jwt-Assertion"] = token(email=email, **claims)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 5555)),
                             base_url=STUDIO, headers=headers)


def at_the_page(port: int, name: str | None = None, secure: bool = True):
    """A browser at a page's own address: what the tunnel hands the page port, with no gate in front.
    Cookies are sent by hand (`Cookie`), as a browser would: this client keeps none."""
    headers = {"Host": name or f"p{port}-studio.example.com", "X-Forwarded-For": "203.0.113.5"}
    if secure:
        headers["X-Forwarded-Proto"] = "https"
    return httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", headers=headers)


def set_cookies(answer) -> dict:
    """name → (value, the whole Set-Cookie) for what an answer sets."""
    return {value.split("=", 1)[0]: (value.split(";", 1)[0].split("=", 1)[1], value)
            for value in answer.headers.get_list("set-cookie")}


def carrying(**cookies) -> dict:
    return {"Cookie": "; ".join(f"{name}={value}" for name, value in cookies.items())}


async def a_project(app, files: dict | None = None) -> dict:
    async with at_the_studio(app, OWNER) as owner:
        made = (await owner.post("/api/projects", json={"name": "Page"}, headers={"Origin": STUDIO})).json()
    folder = Path(app.state.studio.store.workspace(made["id"]))
    for name, text in {"index.html": "<!doctype html><title>t</title><p>the page</p>", **(files or {})}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)
    return made


async def a_ticket(app, port: int, email: str | None = GUEST, to: str = "/", name: str | None = None, **claims):
    """The first two steps, as a browser makes them → (this browser's state, where the studio sends it)."""
    name = name or f"p{port}-studio.example.com"
    async with at_the_page(port, name) as page:
        asked = await page.get(to, headers=HTML)
    assert asked.status_code == 302, asked.text
    state = set_cookies(asked)[STATE][0]
    async with at_the_studio(app, email, **claims) as person:
        given = await person.get(asked.headers["location"][len(STUDIO):])
    assert given.status_code == 302, given.text
    return state, given.headers["location"].split(name, 1)[1]


async def a_pass(app, port: int, email: str | None = GUEST, name: str | None = None, **claims) -> str:
    """The whole way in → the pass's value."""
    state, place = await a_ticket(app, port, email, name=name, **claims)
    async with at_the_page(port, name) as page:
        entered = await page.get(place, headers=carrying(**{STATE: state}))
    assert entered.status_code == 302, entered.text
    return set_cookies(entered)[PASS][0]


async def test_a_page_with_no_pass_asks_the_studio_and_the_person_is_let_in_with_no_screen(vouching):
    made = await a_project(vouching, {"sub/page.html": "<!doctype html><p>deeper</p>"})
    name = f"p{made['port']}-studio.example.com"
    assert made["preview_url"] == f"https://{name}/"
    async with at_the_page(made["port"]) as page:
        # 1. The frame asks for the page. Nothing vouches for this browser here yet: it is given a
        #    state of its own and sent to the studio with that state's mark.
        first = await page.get("/sub/page.html?a=1&b=%2F", headers=HTML)
        assert first.status_code == 302 and first.headers["cache-control"] == "no-store"
        state, kept = set_cookies(first)[STATE]
        assert all(part in kept for part in ("; HttpOnly", "; SameSite=Lax", "; Secure", "; Path=/")) and "Domain" not in kept
        asked = first.headers["location"]
        assert asked == (f"{STUDIO}{PASS_PATH}?to=" + quote(f"https://{name}/sub/page.html?a=1&b=%2F", safe="")
                         + f"&state={state_mark(state)}")
        assert state not in asked                           # the state itself never travels in an address
        # 2. The studio, where the gate has signed the person in, gives a ticket for that page.
        async with at_the_studio(vouching) as person:
            given = await person.get(asked[len(STUDIO):])
        assert given.status_code == 302 and given.headers["cache-control"] == "no-store"
        there = urlsplit(given.headers["location"])
        assert (there.scheme, there.netloc, there.path) == ("https", name, ENTER_PATH)
        assert parse_qs(there.query)["to"] == ["/sub/page.html?a=1&b=%2F"]
        # 3. The page's own port turns the ticket into the pass and goes on to what was asked for.
        entered = await page.get(f"{there.path}?{there.query}", headers=carrying(**{STATE: state}))
        assert entered.status_code == 302 and entered.headers["location"] == "/sub/page.html?a=1&b=%2F"
        value, kept = set_cookies(entered)[PASS]
        assert all(part in kept for part in ("; HttpOnly", "; SameSite=Lax", "; Secure", "; Path=/")) and "Domain" not in kept
        #    The state has done its work and is taken away: its mark is good for nothing after this.
        assert set_cookies(entered)[STATE][0] == "" and "Max-Age=0" in set_cookies(entered)[STATE][1]
        # 4. With the pass the page loads, and so does everything it asks for.
        mine = carrying(**{PASS: value})
        shown = await page.get("/sub/page.html?a=1&b=%2F", headers={**HTML, **mine})
        assert shown.status_code == 200 and "deeper" in shown.text
        assert (await page.get("/__studio/here.gif", headers=mine)).status_code == 200
        assert (await page.post("/__studio/session", content=b"{}", headers=mine)).status_code != 401
        # A browser that already holds a state uses it as it is: several frames asking at once all
        # match, and it is not given again (it never lives longer than it was first given for).
        again = await page.get("/", headers={**HTML, **carrying(**{STATE: state})})
        assert "set-cookie" not in again.headers and f"state={state_mark(state)}" in again.headers["location"]


async def test_without_a_pass_nothing_but_the_way_in_is_answered(vouching):
    made = await a_project(vouching, {".env": "SECRET=1", "data.json": "{}"})
    async with at_the_page(made["port"]) as page:
        for path in ("/data.json", "/__studio/here.gif", "/__studio/files/.env", "/__studio/files/index.html",
                     "/__studio/bridge.js", "/__studio/back?to=https%3A%2F%2Fstudio.example.com%2F"):
            answer = await page.get(path)                       # not asking for a page: no redirect either
            assert answer.status_code == 401 and "the page" not in answer.text, path
        assert (await page.post("/", content=b"x", headers=HTML)).status_code == 401
        assert (await page.post("/__studio/session", content=b"{}")).status_code == 401
        assert (await page.head("/", headers=HTML)).status_code == 401
        api = await page.get("/api/thing", headers=HTML)     # an app's own /api page gets in too
        assert api.status_code == 302 and api.headers["location"].startswith(f"{STUDIO}{PASS_PATH}?to=")
        for method in ("post", "head", "put"):                  # the way in is a page load, nothing else
            answer = await getattr(page, method)(f"{ENTER_PATH}?ticket=x&to=/")
            assert answer.status_code == 403 and "set-cookie" not in answer.headers, method


@pytest.mark.parametrize("host", ["P{port}-STUDIO.Example.COM", "p{port}-studio.example.com.", "p{port}-studio.example.com:443",
                                  "p{port}-studio.example.com:80"])
async def test_the_name_is_the_same_name_however_it_is_written(vouching, host):
    made = await a_project(vouching)
    value = await a_pass(vouching, made["port"])
    async with at_the_page(made["port"], host.format(port=made["port"])) as page:
        assert (await page.get("/data.json")).status_code == 401
        assert (await page.get("/", headers=HTML)).status_code == 302
        assert (await page.get("/", headers={**HTML, **carrying(**{PASS: value})})).status_code == 200


async def test_a_socket_needs_the_pass_too(vouching):
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    value = await a_pass(vouching, made["port"])
    reached, sent = [], []
    guard = vouching.state.studio.previews.guard(lambda scope, receive, send: _reach(reached, scope))

    def socket(cookie: str | None, path: str = "/live"):
        headers = [(b"host", name.encode()), (b"x-forwarded-for", b"203.0.113.5")]
        return {"type": "websocket", "path": path, "scheme": "wss", "client": ("127.0.0.1", 5), "query_string": b"",
                "headers": headers + ([(b"cookie", cookie.encode())] if cookie else [])}

    async def send(message):
        sent.append(message)

    await guard(socket(None), None, send)
    await guard(socket(f"{PASS}=nonsense"), None, send)
    await guard(socket(None, ENTER_PATH), None, send)                    # the way in is not a socket's
    assert [m["code"] for m in sent] == [4401, 4401, 4401] and not reached
    await guard(socket(f"other=1; {PASS}={value}"), None, send)
    assert len(reached) == 1 and reached[0]["state"]["gate_email"] == GUEST


async def _reach(reached: list, scope) -> None:
    reached.append(scope)


async def test_a_pass_is_for_one_page_and_one_kind_and_cannot_be_made_up(vouching):
    one, two = await a_project(vouching), await a_project(vouching)
    name = f"p{one['port']}-studio.example.com"
    good = await a_pass(vouching, one["port"])
    body, signature = good.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    assert payload == {"k": "pass", "h": name, "e": GUEST, "x": payload["x"]}

    def packed(**changes) -> str:
        again = base64.urlsafe_b64encode(json.dumps({**payload, **changes}, separators=(",", ":"), sort_keys=True).encode())
        return again.rstrip(b"=").decode()

    def signed_with(secret: bytes, **changes) -> str:
        again = packed(**changes)
        return again + "." + hmac.new(secret, again.encode(), hashlib.sha256).hexdigest()

    state, place = await a_ticket(vouching, one["port"])
    ticket = parse_qs(urlsplit(place).query)["ticket"][0]
    wrong = [packed(e=OWNER) + "." + signature, packed(h=f"p{two['port']}-studio.example.com") + "." + signature,
             packed(x=payload["x"] + 99999) + "." + signature, body + "." + "0" * 64, body, "", "a.b.c", good + "x", good[:-1],
             "é.é", ticket,                                                        # a ticket is not a pass
             PagePass(STUDIO, PAGES)._sign({**payload, "e": OWNER}),             # another studio's, or this one before a restart
             # The access key never says who someone is: knowing it makes no pass.
             signed_with(hmac.new(KEY.encode(), b"studio2-page-pass-v1", hashlib.sha256).digest(), e=OWNER),
             signed_with(KEY.encode(), e=OWNER), signed_with(token_for(KEY).encode(), e=OWNER), signed_with(b"", e=OWNER)]
    async with at_the_page(one["port"]) as page:
        for value in wrong:
            answer = await page.get("/__studio/files/index.html", headers={"Cookie": f"{PASS}={value}".encode("latin-1")})
            assert answer.status_code == 401, value
        assert (await page.get("/", headers=carrying(studio2_page=good))).status_code == 401    # only under its own name
    async with at_the_page(two["port"]) as page:        # the pass for one page is nothing at another
        assert (await page.get("/", headers=carrying(**{PASS: good}))).status_code == 401
        refused = await page.get(place, headers=carrying(**{STATE: state}))
        assert refused.status_code == 403 and "set-cookie" not in refused.headers
        assert (await page.get(f"{ENTER_PATH}?ticket={good}&to=/", headers=carrying(**{STATE: state}))).status_code == 403


async def test_a_ticket_works_only_in_the_browser_it_was_asked_for(vouching):
    """Someone signed in can ask for a ticket and hand the link to another person. Opened there it
    must set nothing, or that person's browser would carry the first one's pass and be taken for them."""
    made = await a_project(vouching)
    state, place = await a_ticket(vouching, made["port"], GUEST)
    other_state, _other_place = await a_ticket(vouching, made["port"], OWNER)
    async with at_the_page(made["port"]) as page:
        # A browser that holds no state: a page that says so and goes nowhere by itself.
        for cookies in ({}, carrying(**{STATE: state[:-1]}), carrying(studio2_state=state), carrying(**{STATE: "Z" * 64})):
            refused = await page.get(place, headers=cookies)
            assert refused.status_code == 403 and "set-cookie" not in refused.headers and "location" not in refused.headers, cookies
            assert "did not finish here" in refused.text and "cookies are blocked" in refused.text and 'href="/"' in refused.text
        # A browser that holds another state: nothing is set, and it is sent to begin again as itself.
        for cookies in (carrying(**{STATE: other_state}), carrying(**{STATE: "0" * 64}), carrying(**{STATE: state_mark(state)})):
            again = await page.get(place, headers=cookies)
            assert again.status_code == 302 and again.headers["location"] == "/" and "set-cookie" not in again.headers, cookies
        entered = await page.get(place, headers=carrying(**{STATE: state}))
        assert entered.status_code == 302 and PASS in set_cookies(entered)


async def test_a_mark_someone_read_is_good_for_nothing_once_the_person_is_in(vouching):
    """The mark travels in an address, so it can be read (a log, a history). The owner goes in; a
    guest who read the owner's mark asks for a ticket with it and gets the owner to open the link."""
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    async with at_the_page(made["port"]) as page:
        first = await page.get("/", headers=HTML)
        state, mark = set_cookies(first)[STATE][0], parse_qs(urlsplit(first.headers["location"]).query)["state"][0]
        async with at_the_studio(vouching, OWNER) as owner:
            given = await owner.get(first.headers["location"][len(STUDIO):])
        entered = await page.get(given.headers["location"].split(name, 1)[1], headers=carrying(**{STATE: state}))
        owners = set_cookies(entered)[PASS][0]
        async with at_the_studio(vouching, GUEST) as guest:
            trap = (await guest.get(PASS_PATH, params={"to": f"https://{name}/", "state": mark})).headers["location"].split(name, 1)[1]
        # The owner's browser now: its own pass, and no state (it was taken away on the way in).
        opened = await page.get(trap, headers=carrying(**{PASS: owners}))
        assert opened.status_code == 302 and "set-cookie" not in opened.headers        # stays the owner
        # Even had the browser kept the state, a browser that is already in is not given another pass.
        opened = await page.get(trap, headers=carrying(**{PASS: owners, STATE: state}))
        assert opened.status_code == 302 and "set-cookie" not in opened.headers
        # And with the pass gone too: nothing to match, nothing set.
        assert (await page.get(trap)).status_code == 403


async def test_two_frames_of_one_browser_asking_at_once_both_get_in(vouching):
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    async with at_the_page(made["port"]) as page:
        one, two = await page.get("/a", headers=HTML), await page.get("/b", headers=HTML)   # neither has seen a state yet
        kept = set_cookies(two)[STATE][0]                                                   # the browser keeps the later one
        assert set_cookies(one)[STATE][0] != kept
        async with at_the_studio(vouching) as person:
            first = (await person.get(one.headers["location"][len(STUDIO):])).headers["location"].split(name, 1)[1]
            second = (await person.get(two.headers["location"][len(STUDIO):])).headers["location"].split(name, 1)[1]
            # The first frame's ticket was asked for with a state the browser no longer holds: it begins again…
            again = await page.get(first, headers=carrying(**{STATE: kept}))
            assert again.status_code == 302 and again.headers["location"] == "/a" and "set-cookie" not in again.headers
            retry = await page.get("/a", headers={**HTML, **carrying(**{STATE: kept})})
            assert "set-cookie" not in retry.headers
            third = (await person.get(retry.headers["location"][len(STUDIO):])).headers["location"].split(name, 1)[1]
        # …and gets in with the state the browser does hold.
        entered = await page.get(third, headers=carrying(**{STATE: kept}))
        value = set_cookies(entered)[PASS][0]
        assert entered.headers["location"] == "/a"
        # The second frame arrives after: the pass is there, the state is gone. It goes straight on.
        late = await page.get(second, headers=carrying(**{PASS: value}))
        assert late.status_code == 302 and late.headers["location"] == "/b" and "set-cookie" not in late.headers


async def test_two_passes_for_different_people_are_nobody(vouching):
    """An app could once set a cookie of the pass's name; whatever lands beside the person's own
    pass, a pass someone else placed never decides who this is."""
    made = await a_project(vouching, {".env": "SECRET=1"})
    guest, owner = await a_pass(vouching, made["port"], GUEST), await a_pass(vouching, made["port"], OWNER)
    async with at_the_page(made["port"]) as page:
        for header in (f"{PASS}={guest}; {PASS}={owner}", f"{PASS}={owner}; {PASS}={guest}"):
            assert (await page.get("/__studio/files/.env", headers={"Cookie": header})).status_code == 401, header
        fine = await page.get("/", headers={**HTML, "Cookie": f"{PASS}=junk; {PASS}={guest}; {PASS}={guest}"})
        assert fine.status_code == 200                      # junk, or the same pass twice, locks nobody out
    # And an app's answer never sets one: the page server drops the studio's own cookie names.
    scope = {"headers": [(b"host", b"p1-studio.example.com")], "scheme": "https"}
    passed = PreviewApp._back_to_page(scope, [
        (b"set-cookie", f"{PASS}={owner}; Path=/; Secure".encode()), (b"set-cookie", f"studio2_page={owner}; Domain=example.com".encode()),
        (b"set-cookie", f"{STATE}=x; Path=/".encode()), (b"set-cookie", b"studio2_state=x"), (b"set-cookie", b"studio2_access=x"),
        (b"set-cookie", b"CF_Authorization=x"), (b"set-cookie", b"session=abc; Path=/; HttpOnly")], 9, "127.0.0.1:9")
    assert passed == [(b"set-cookie", b"session=abc; Path=/; HttpOnly")]
    # Read as a browser reads it: a cookie set with no name is sent exactly like one with that name.
    for value in (f"={PASS}=x; Path=/; Secure", "=studio2_page=x; Domain=example.com", f" = {STATE}=x", "STUDIO2_PAGE=x",
                  "=__host-studio2_state=x", "==studio2_access=x", "=CF_Authorization", f"{PASS}", f" {PASS} =x"):
        assert sets_studios_own(value), value
        assert PreviewApp._back_to_page(scope, [(b"set-cookie", value.encode())], 9, "127.0.0.1:9") == [], value
    for value in ("session=studio2_page", "my_studio2_page=x", "x=__Host-studio2_page=y", "=plain", "studio2_pages=x"):
        assert not sets_studios_own(value), value
    # Nor may an app clear the whole site's cookies in this browser (the person's sign-in everywhere).
    assert PreviewApp._back_to_page(scope, [(b"clear-site-data", b'"cookies"'), (b"x-kept", b"1")], 9, "127.0.0.1:9") == [(b"x-kept", b"1")]


async def test_a_pass_ends(vouching, monkeypatch):
    made = await a_project(vouching)
    state, place = await a_ticket(vouching, made["port"], exp=int(time.time()) + 300)
    async with at_the_page(made["port"]) as page:
        entered = await page.get(place, headers=carrying(**{STATE: state}))
        value, kept = set_cookies(entered)[PASS]
        # It ends with the sign-in at the studio it was given for (the gate token's own expiry).
        assert 290 <= int(kept.split("Max-Age=")[1].split(";")[0]) <= 300
        assert (await page.get("/", headers=carrying(**{PASS: value}))).status_code == 200
        now = time.time()
        monkeypatch.setattr(access.time, "time", lambda: now + 301)
        assert (await page.get("/", headers=carrying(**{PASS: value}))).status_code == 401
    monkeypatch.undo()
    # Without a gate's expiry (the key cookie): thirty days at the latest.
    async with at_the_page(made["port"]) as page:
        asked = await page.get("/", headers=HTML)
        async with at_the_studio(vouching, None) as keyed:
            keyed.cookies.set(COOKIE, token_for(KEY))
            given = await keyed.get(asked.headers["location"][len(STUDIO):])
        entered = await page.get(given.headers["location"].split(".example.com", 1)[1],
                                 headers=carrying(**{STATE: set_cookies(asked)[STATE][0]}))
    assert abs(int(set_cookies(entered)[PASS][1].split("Max-Age=")[1].split(";")[0]) - access.MAX_AGE) <= 5
    # A restart ends every pass: the key they are signed with is made at start and kept nowhere.
    passes = vouching.state.studio.page_pass
    assert passes.secret != PagePass(STUDIO, PAGES).secret and len(passes.secret) == 32
    value = await a_pass(vouching, made["port"])
    passes.secret = PagePass(STUDIO, PAGES).secret                       # as after a restart
    async with at_the_page(made["port"]) as page:
        mine = carrying(**{PASS: value})
        assert (await page.get("/data.json", headers=mine)).status_code == 401
        fresh = await page.get("/", headers={**HTML, **mine})            # the next page load gets a new one by itself
        assert fresh.status_code == 302 and fresh.headers["location"].startswith(f"{STUDIO}{PASS_PATH}?to=")


async def test_a_ticket_lasts_a_minute(vouching, monkeypatch):
    made = await a_project(vouching)
    state, place = await a_ticket(vouching, made["port"])
    now = time.time()
    monkeypatch.setattr(access.time, "time", lambda: now + 61)
    async with at_the_page(made["port"]) as page:
        late = await page.get(place, headers=carrying(**{STATE: state}))
    assert late.status_code == 403 and "location" not in late.headers and "set-cookie" not in late.headers
    assert "more than a minute old" in late.text and f'href="{STUDIO}/"' in late.text


async def test_the_studio_gives_a_ticket_only_to_someone_signed_in_and_only_for_its_own_pages(vouching):
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    mark = state_mark("a" * 64)
    ask = {"to": f"https://{name}/", "state": mark}
    async with at_the_studio(vouching, None) as stranger:
        asked = await stranger.get(PASS_PATH, params=ask, headers=HTML)
        assert asked.status_code == 302 and asked.headers["location"].startswith(f"{STUDIO}/login?next=")
        assert (await stranger.get(PASS_PATH, params=ask)).status_code == 401
    async with at_the_studio(vouching) as person:
        for elsewhere in ("https://studio.example.com/", "https://evil.example.org/", f"https://{name}.evil.org/",
                          f"https://x{name}/", f"https://{name}:8443/", f"https://someone@{name}/", f"//{name}/",
                          f"ftp://{name}/", f"https://{name}@evil.org/", "https://pabc-studio.example.com/",
                          "https://p-studio.example.com/", "https://p123456-studio.example.com/",
                          f"https://{name}/\\evil", "javascript:alert(1)", "",
                          f"http://{name}/"):                    # behind https nothing is given over http
            answer = await person.get(PASS_PATH, params={"to": elsewhere, "state": mark})
            assert answer.status_code == 400 and "location" not in answer.headers, elsewhere
        for state in ("", "short", "A" * 64, "g" * 64, mark + "0"):         # the mark of a browser's state, nothing else
            answer = await person.get(PASS_PATH, params={"to": f"https://{name}/", "state": state})
            assert answer.status_code == 400, state
        assert (await person.get(PASS_PATH, params={"to": f"https://{name}/"})).status_code == 400
        assert (await person.post(PASS_PATH, params=ask, headers={"Origin": STUDIO})).status_code == 400
        # A page load gets one; a picture, a script or a fetch that a page asks for does not.
        for kind, status in (("document", 302), ("iframe", 302), ("frame", 302), ("IFrame", 302), ("image", 400),
                             ("script", 400), ("empty", 400), ("style", 400), ("", 400)):
            assert (await person.get(PASS_PATH, params=ask, headers={"Sec-Fetch-Dest": kind})).status_code == status, kind
        named = await person.get(PASS_PATH, params={"to": "https://SITE-studio.example.com/a", "state": mark})   # the name set by hand
        assert named.status_code == 302 and urlsplit(named.headers["location"]).netloc == "site-studio.example.com"
        dotted = await person.get(PASS_PATH, params={"to": f"https://{name}./", "state": mark})                  # a final dot is the same name
        assert dotted.status_code == 302 and urlsplit(dotted.headers["location"]).netloc == name


async def test_behind_https_nothing_of_the_way_in_is_ever_plain(vouching):
    """Whatever scheme a request claims, the studio's own address decides: https there, https and
    `Secure` everywhere on the way in."""
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    async with at_the_page(made["port"], secure=False) as page:
        first = await page.get("/x", headers=HTML)
        assert quote(f"https://{name}/x", safe="") in first.headers["location"] and "; Secure" in set_cookies(first)[STATE][1]
        async with at_the_studio(vouching) as person:
            given = await person.get(first.headers["location"][len(STUDIO):])
        assert given.headers["location"].startswith(f"https://{name}{ENTER_PATH}?")
        entered = await page.get(given.headers["location"].split(name, 1)[1], headers=carrying(**{STATE: set_cookies(first)[STATE][0]}))
        assert entered.status_code == 302 and "; Secure" in set_cookies(entered)[PASS][1]


async def test_the_studio_itself_never_takes_a_pass(vouching):
    made = await a_project(vouching)
    value = await a_pass(vouching, made["port"], OWNER)
    async with at_the_studio(vouching, None) as stranger:
        assert (await stranger.get("/api/projects", headers=carrying(**{PASS: value}))).status_code == 401
        assert (await stranger.get("/api/health", headers=carrying(**{PASS: value}))).status_code == 401
    async with at_the_page(made["port"], "studio.example.com") as page:     # nor a page port under the studio's name
        assert (await page.get("/", headers=carrying(**{PASS: value}))).status_code == 401


async def test_the_pass_says_who_the_person_is_as_the_gate_would(vouching):
    made = await a_project(vouching, {".env": "SECRET=1"})
    for email, status in ((OWNER, 200), (GUEST, 404)):     # key files are the owner's alone, with a pass as with the gate
        mine = carrying(**{PASS: await a_pass(vouching, made["port"], email)})
        async with at_the_page(made["port"]) as page:
            assert (await page.get("/__studio/files/.env", headers=mine)).status_code == status, email
            assert (await page.get("/__studio/files/index.html", headers=mine)).status_code == 200


async def test_a_browser_that_keeps_no_cookies_is_told_so_and_nothing_goes_round(vouching):
    made = await a_project(vouching)
    name = f"p{made['port']}-studio.example.com"
    async with at_the_page(made["port"]) as page:
        for _ in range(3):                                   # however often it tries, each try ends the same way
            asked = await page.get("/report?x=1", headers=HTML)
            async with at_the_studio(vouching) as person:
                given = await person.get(asked.headers["location"][len(STUDIO):])
            ended = await page.get(given.headers["location"].split(name, 1)[1])         # it kept nothing: no state
            assert ended.status_code == 403 and "location" not in ended.headers and "set-cookie" not in ended.headers
            assert "cookies are blocked" in ended.text and 'href="/report?x=1"' in ended.text


async def test_the_pass_the_state_and_the_ticket_are_never_the_apps(vouching):
    assert set(NOT_THE_APPS) >= {"studio2_page", "studio2_state", PASS, STATE, "studio2_access", "CF_Authorization"}
    assert without_access_cookie(f"a=1; {PASS}=x.y; studio2_page=x.y; {STATE}=s; studio2_state=s; b=2".encode()) == b"a=1; b=2"
    assert parse_cookies(f"a=1; {PASS}=x.y; {STATE}=s") == [("a", "1")]
    reached = []
    guard = vouching.state.studio.previews.guard(lambda scope, receive, send: _reach(reached, scope))
    sent = []

    async def send(message):
        sent.append(message)

    for headers in ([(b"host", b"p8401-studio.example.com")],                                             # the tunnel
                    [(b"host", b"p8401-studio.example.com"), (b"cf-access-jwt-assertion", token().encode())]):   # with the gate too
        await guard({"type": "http", "method": "GET", "path": ENTER_PATH, "query_string": b"ticket=x&to=/",
                     "scheme": "https", "client": ("127.0.0.1", 5), "headers": headers}, None, send)
    assert not reached and [m["status"] for m in sent if m["type"] == "http.response.start"] == [403, 403]


async def test_the_way_back_stays_on_the_page(vouching):
    made = await a_project(vouching)
    for wanted, lands in (("/a/b?c=d", "/a/b?c=d"), ("//evil.org/", "/"), ("https://evil.org/", "/"), ("/\\evil.org", "/"),
                          ("evil", "/"), ("/ok\r\nSet-Cookie: a=b", "/"), ("", "/"), ("/caf%C3%A9?q=a%20b", "/caf%C3%A9?q=a%20b"),
                          ('/"><script>alert(1)</script>', "/%22%3E%3Cscript%3Ealert(1)%3C/script%3E")):
        state, place = await a_ticket(vouching, made["port"])
        ticket = parse_qs(urlsplit(place).query)["ticket"][0]
        async with at_the_page(made["port"]) as page:
            entered = await page.get(ENTER_PATH, params={"ticket": ticket, "to": wanted}, headers=carrying(**{STATE: state}))
        assert entered.status_code == 302 and entered.headers["location"] == lands, wanted
        async with at_the_page(made["port"]) as page:           # and the page that says it did not finish links nowhere else
            ended = await page.get(ENTER_PATH, params={"ticket": ticket, "to": wanted})
        assert ended.status_code == 403 and f'href="{lands}"'.replace("&", "&amp;") in ended.text and "<script>" not in ended.text, wanted
    assert safe_path("/x") == "/x" and safe_path("/x#y") == "/x#y" and safe_path("x") == "/" and safe_path("/\tx") == "/"


async def test_the_gate_still_lets_a_person_in_at_a_page_while_it_stands_there(vouching):
    made = await a_project(vouching)
    async with at_the_page(made["port"]) as page:
        shown = await page.get("/", headers={**HTML, "Cf-Access-Jwt-Assertion": token()})
        assert shown.status_code == 200 and "the page" in shown.text


async def test_the_interface_is_told_to_make_no_trip(vouching, settings):
    async with at_the_studio(vouching) as person:
        assert (await person.get("/api/health")).json()["page_sign_in"] is False
    plain = await started(settings_for(dataclasses.replace(settings, data_dir=settings.data_dir / "other")))
    try:
        assert plain.state.studio.page_pass is None
        async with at_the_studio(plain) as person:
            assert (await person.get("/api/health")).json()["page_sign_in"] is True
            # Without the setting nothing changes: the path is not the studio's, a page sends to the key sign-in.
            made = (await person.post("/api/projects", json={"name": "Page"}, headers={"Origin": STUDIO})).json()
            asked = await person.get(PASS_PATH, params={"to": f"https://p{made['port']}-studio.example.com/", "state": "a" * 64})
            assert asked.status_code not in (302, 400)
        async with at_the_page(made["port"]) as page:
            sent = await page.get("/", headers=HTML)
            assert sent.status_code == 302 and "/login?next=" in sent.headers["location"]
            assert PASS_PATH not in sent.headers["location"] and "set-cookie" not in sent.headers
            assert (await page.get(f"{ENTER_PATH}?ticket=x")).status_code == 401
            keyed = await page.get("/", headers={**HTML, **carrying(**{COOKIE: token_for(KEY)})})     # the key cookie, as before
            assert keyed.status_code == 200
    finally:
        await plain.state.studio.stop()


def test_the_setting_is_checked_before_anything_starts(settings):
    good = settings_for(settings, page_pass=STUDIO)
    check_page_pass(good)
    check_page_pass(dataclasses.replace(good, page_pass=None))
    for wrong in (dataclasses.replace(good, page_pass="studio.example.com"),                 # not an address
                  dataclasses.replace(good, page_pass="http://studio.example.com"),            # not https
                  dataclasses.replace(good, page_pass="https://studio.example.com/somewhere"),
                  dataclasses.replace(good, page_pass="https://someone@studio.example.com"),
                  dataclasses.replace(good, page_pass="https://studio.example.com:notaport"),
                  dataclasses.replace(good, page_pass="https://p8401-studio.example.com"),    # a page's own name
                  dataclasses.replace(good, page_pass="https://elsewhere.example.org"),        # not this studio's
                  dataclasses.replace(good, page_hosts=None)):
        with pytest.raises(SystemExit) as stopped:
            check_page_pass(wrong)
        assert "Nothing was started." in str(stopped.value)


def test_a_page_name_is_matched_whole():
    passes = PagePass(STUDIO, PAGES)
    assert passes.is_page("p8401-studio.example.com") and passes.is_page("site-studio.example.com")
    for name in ("studio.example.com", "p-studio.example.com", "p8401-studio.example.com.evil.org", "xp8401-studio.example.com",
                 "p8401-studioXexample.com", "p84a1-studio.example.com", "example.com", ""):
        assert not passes.is_page(name), name
    assert not PagePass(STUDIO, {8403: "site-studio.example.com"}).is_page("p8401-studio.example.com")
    plain = PagePass("http://studio.example.com", PAGES)        # without https the names carry no prefix
    assert (plain.cookie_name, plain.state_name, plain.scheme) == ("studio2_page", "studio2_state", "http")
