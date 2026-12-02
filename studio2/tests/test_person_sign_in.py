"""On a shared studio each person's app sign-in is their own (CONTRACT.md, "On a shared studio: each
person's own"), and the gate's token never reaches a project's app ("The gate's token is never an
app's to see")."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest_asyncio

from studio2_server import session as signin
from studio2_server import tools
from studio2_server.session import Whom

A, B = "person.a@example.com", "person.b@example.com"
COOKIE_A, COOKIE_B = "a-c00kie-51e0", "b-c00kie-77d2"
TOKEN_A = "a-t0ken-90c3"
GATE_TOKEN = "gate-t0ken-3f81"
URL = "http://127.0.0.1:8201/"


# -- helpers ---------------------------------------------------------------------------------------
def shared_sessions(on: list[str] | None = None):
    """Sessions of a shared studio with one project, p_1 on page port 8201, where `on` have the option on."""
    project = {"id": "p_1"}
    sessions = signin.Sessions(lambda: True, lambda pid: project if pid == "p_1" else None,
                               lambda port: "p_1" if port == 8201 else None)
    sessions.consent.set("p_1", list(on or []))
    sessions.note_set_cookies("p_1", {"path": "/", "headers": []}, ["sid=x; Path=/; HttpOnly"])
    return sessions, project


def page_load(email: str | None, cookie: str) -> dict:
    """A page load of the project in a person's browser, as the access guard hands it on."""
    scope = {"type": "http", "method": "GET", "path": "/", "headers": [
        (b"cookie", cookie.encode()), (b"sec-fetch-dest", b"iframe"), (b"sec-fetch-site", b"same-site")]}
    if email is not None:
        scope["state"] = {"gate_email": email}
    return scope


def report(email: str | None, local: list, cookie: str = "") -> tuple[dict, bytes]:
    scope = {"type": "http", "method": "POST", "path": signin.REPORT_PATH, "scheme": "http", "headers": [
        (b"cookie", cookie.encode()), (b"host", b"127.0.0.1:8201"), (b"origin", b"http://127.0.0.1:8201"), (b"content-type", b"application/json"),
        (b"sec-fetch-site", b"same-origin")]}
    if email is not None:
        scope["state"] = {"gate_email": email}
    return scope, json.dumps({"local": local, "session": []}).encode()


def through_the_gate(app, email: str):
    """The app as the access guard hands it a request the gate signed in as `email`."""
    async def signed_in(received, receive, send):
        if received["type"] == "http":
            received = {**received, "state": {**(received.get("state") or {}), "gate_email": email}}
        await app(received, receive, send)
    return signed_in


@pytest_asyncio.fixture
async def people(app, settings):
    """A shared studio and two people at its door, neither of them its owner."""
    settings.shared = True
    made = {who: httpx.AsyncClient(transport=httpx.ASGITransport(app=through_the_gate(app, email)),
                                   base_url="http://127.0.0.1:8200") for who, email in (("a", A), ("b", B))}
    try:
        yield made
    finally:
        for client in made.values():
            await client.aclose()
        settings.shared = False


# -- what is kept, and for whom --------------------------------------------------------------------
def test_a_page_load_or_report_is_kept_only_for_the_person_the_gate_signed_it_in_with():
    sessions, _ = shared_sessions([A, B])
    sessions.note_request("p_1", page_load(A, f"sid={COOKIE_A}"))
    scope, body = report(A, [["token", TOKEN_A]], f"sid={COOKIE_A}")
    sessions.report("p_1", scope, body, False)
    assert sessions._person[("p_1", A)].cookies == [("sid", COOKIE_A)]
    assert sessions._person[("p_1", A)].local == [("token", TOKEN_A)]
    assert sessions.holds("p_1", Whom(B))["person"] is False
    # Without the gate's email there is nobody: nothing is kept, not even that something was sent.
    sessions.forget("p_1")
    sessions.note_request("p_1", page_load(None, f"sid={COOKIE_A}"))
    sessions.note_request("p_1", page_load("", f"sid={COOKIE_A}"))
    scope, body = report(None, [["token", TOKEN_A]])
    sessions.report("p_1", scope, body, False)
    assert not sessions._person and not sessions._seen


def test_a_look_for_one_person_never_starts_with_anothers():
    sessions, project = shared_sessions([A, B])
    sessions.note_request("p_1", page_load(A, f"sid={COOKIE_A}"))
    mine = sessions.plan(URL, Whom(A.upper()))           # letter case does not matter
    assert mine.person is not None and [c["value"] for c in mine.cookies()] == [COOKIE_A]
    for whom in (Whom(B), Whom(""), None, A, {"email": A}):   # another person, nobody, not a Whom at all
        plan = sessions.plan(URL, whom)
        assert plan.person is None and COOKIE_A not in json.dumps(plan.storage_state())
        assert plan.note is None or (A not in plan.note and COOKIE_A not in plan.note)   # nothing said about A's
    # B switched off: still never A's, and B is told only about B.
    sessions.consent.set("p_1", [A])
    sessions.note_request("p_1", page_load(B, f"sid={COOKIE_B}"))
    plan = sessions.plan(URL, Whom(B))
    assert plan.person is None and "person who started this request" in plan.note
    assert A not in plan.note and COOKIE_A not in plan.note and COOKIE_B not in plan.note
    assert sessions.holds("p_1", Whom(B)) == {"person": False, "kept": False, "seen": True}


def test_switching_off_forgets_only_that_persons_and_deleting_forgets_everyones():
    sessions, project = shared_sessions([A, B])
    sessions.note_request("p_1", page_load(A, f"sid={COOKIE_A}"))
    sessions.note_request("p_1", page_load(B, f"sid={COOKIE_B}"))
    sessions.consent.set("p_1", [B])
    sessions.forget_person("p_1", Whom(A))
    assert sessions.holds("p_1", Whom(A))["person"] is False and sessions.holds("p_1", Whom(B))["person"] is True
    sessions.forget_person("p_1", None)                  # nobody: nothing happens to anyone
    assert sessions.holds("p_1", Whom(B))["person"] is True
    sessions.forget("p_1")
    assert not sessions.anyone("p_1")


def test_the_app_deleting_its_cookie_drops_it_only_from_that_persons():
    sessions, _ = shared_sessions([A, B])
    sessions.note_request("p_1", page_load(A, f"sid={COOKIE_A}"))
    sessions.note_request("p_1", page_load(B, f"sid={COOKIE_B}"))
    sessions.note_set_cookies("p_1", {"path": "/logout", "headers": [], "state": {"gate_email": B}},
                              ["sid=; Path=/; Max-Age=0"])
    assert sessions._person[("p_1", B)].cookies == [] and sessions._person[("p_1", A)].cookies == [("sid", COOKIE_A)]


def test_a_studio_that_is_not_shared_has_one_person():
    project = {"id": "p_1"}
    sessions = signin.Sessions(lambda: False, lambda pid: project, lambda port: "p_1")
    sessions.note_set_cookies("p_1", {"path": "/", "headers": []}, ["sid=x; Path=/"])
    sessions.note_request("p_1", page_load(None, f"sid={COOKIE_A}"))      # on the machine, no gate
    assert sessions.plan(URL, Whom()).person is not None
    assert sessions.plan(URL, Whom(B)).person is not None                  # whoever: the one person
    assert sessions.plan(URL).person is None                               # nobody said: nobody's (fail closed)


# -- the setting, through the API --------------------------------------------------------------------
async def test_each_person_sets_it_for_themselves_and_sees_only_their_own(people, client, studio, project):
    pid = project["id"]
    on = await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    assert on.status_code == 200 and on.json()["signed_in_looks"] is True
    assert studio.sessions.consent.people(pid) == [A]
    assert (await people["a"].get(f"/api/projects/{pid}")).json()["signed_in_looks"] is True
    assert (await people["b"].get(f"/api/projects/{pid}")).json()["signed_in_looks"] is False
    assert [p["signed_in_looks"] for p in (await people["b"].get("/api/projects")).json() if p["id"] == pid] == [False]
    assert (await client.get(f"/api/projects/{pid}")).json()["signed_in_looks"] is False    # nobody
    for answer in (on, await people["a"].get("/api/projects"), await people["b"].get(f"/api/projects/{pid}"),
                   await people["b"].get("/api/projects"), await client.get(f"/api/projects/{pid}")):
        assert "signed_in_people" not in answer.text and A not in answer.text
    # Switching on twice keeps one entry; switching off takes out only the asker.
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    await people["b"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    assert studio.sessions.consent.people(pid) == [A, B]
    off = await people["b"].patch(f"/api/projects/{pid}", json={"signed_in_looks": False})
    assert off.json()["signed_in_looks"] is False and studio.sessions.consent.people(pid) == [A]
    # Nothing of it is in the project's events.
    assert A not in json.dumps(studio.log(pid).read()) and B not in json.dumps(studio.log(pid).read())


async def test_without_the_gates_email_it_cannot_be_switched_on(people, client, studio, project):
    pid = project["id"]
    refused = await client.patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_for_shared"
    assert (await client.patch(f"/api/projects/{pid}", json={"signed_in_looks": False})).status_code == 200
    assert studio.sessions.consent.people(pid) == []


async def test_the_fifty_first_person_is_refused(people, studio, project):
    pid = project["id"]
    studio.sessions.consent.set(pid, [f"person{n}@example.com" for n in range(signin.PEOPLE_LIMIT)])
    refused = await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "too_many_people"
    assert A not in studio.sessions.consent.people(pid)
    # One of them switching off is still let through.
    studio.sessions.consent.set(pid, [*studio.sessions.consent.people(pid)[:-1], B])
    assert (await people["b"].patch(f"/api/projects/{pid}", json={"signed_in_looks": False})).status_code == 200


async def test_switching_off_through_the_api_forgets_only_the_askers(people, studio, project):
    pid = project["id"]
    for who in ("a", "b"):
        await people[who].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    studio.sessions.note_set_cookies(pid, {"path": "/", "headers": []}, ["sid=x; Path=/"])
    studio.sessions.note_request(pid, page_load(A, f"sid={COOKIE_A}"))
    studio.sessions.note_request(pid, page_load(B, f"sid={COOKIE_B}"))
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": False})
    assert studio.sessions.holds(pid, Whom(A))["person"] is False and studio.sessions.holds(pid, Whom(B))["person"] is True
    assert (await people["a"].delete(f"/api/projects/{pid}")).status_code in (200, 204)
    assert not studio.sessions.anyone(pid)


async def test_health_says_whether_the_request_has_a_person(people, client, settings):
    assert (await people["a"].get("/api/health")).json()["person"] is True
    assert (await client.get("/api/health")).json()["person"] is False      # shared, on the machine
    settings.shared = False
    assert (await client.get("/api/health")).json()["person"] is True       # not shared: always


# -- a request remembers who started it ---------------------------------------------------------------
async def test_a_look_in_a_request_carries_only_its_starters_also_from_the_queue(people, client, studio, project, monkeypatch):
    pid = project["id"]
    seen: list = []

    async def look(url, directory, **options):
        seen.append(options.get("whom"))
        return {"image": "look.jpg"}
    monkeypatch.setattr(studio.looker, "look", look)
    # A's request is running; B's waits behind it and looks when it runs.
    first = (await people["a"].post(f"/api/projects/{pid}/turns", json={"text": "slow, please"})).json()["turn_id"]
    assert studio.turns.whom(pid, first) == Whom(A)
    queued = (await people["b"].post(f"/api/projects/{pid}/turns",
                                      json={"text": "look at the page", "queue": True})).json()["queued_id"]
    assert [item["person"] for item in studio.turns.queue[pid] if item["queued_id"] == queued] == [B]
    assert B not in json.dumps(studio.log(pid).read())                      # not in the queued event
    for _ in range(600):      # A's request ends by itself (a Stop would clear the queue too)
        if seen:
            break
        await asyncio.sleep(0.05)
    await studio.turns.wait(pid)
    assert seen == [Whom(B)]
    assert studio.turns.whom(pid, first) is None                          # an ended request: nobody
    # On the machine, without the gate: a request with no person.
    seen.clear()
    await client.post(f"/api/projects/{pid}/turns", json={"text": "look at the page"})
    await studio.turns.wait(pid)
    assert seen == [Whom("")] and studio.sessions.key(seen[0]) is None
    assert not studio.turns.started_by                                   # nothing kept once they ended


async def test_a_tool_called_without_its_request_carries_nobodys(people, studio, project, monkeypatch):
    seen: list = []

    async def look(url, directory, **options):
        seen.append(options.get("whom"))
        return {"image": "look.jpg"}
    monkeypatch.setattr(studio.looker, "look", look)
    await tools.call(studio, project["id"], "look_at_page", {"path": "/"})
    await tools.call(studio, project["id"], "look_at_page", {"path": "/"}, turn_id="t_gone")
    assert seen == [None, None]


async def test_the_studios_own_look_after_a_request_is_its_starters(people, studio, project):
    pid = project["id"]
    seen: list = []

    async def problems(project_id, whom=None):
        seen.append(whom)
        return None
    studio.turns._problems = problems
    await people["b"].post(f"/api/projects/{pid}/turns", json={"text": "Add a paragraph"})
    await studio.turns.wait(pid)
    assert seen == [Whom(B)]


async def test_the_look_routes_and_drawings_carry_the_callers(people, client, studio, project, monkeypatch):
    pid = project["id"]
    seen: list = []

    async def look(url, directory, **options):
        seen.append(options.get("whom"))
        return {"image": "look.jpg"}

    async def shots(url, drawing, directory, stem, whom=None):
        seen.append(whom)
        return []
    monkeypatch.setattr(studio.looker, "look", look)
    monkeypatch.setattr(studio.looker, "drawing_shots", shots)
    await people["a"].get(f"/api/projects/{pid}/look")
    await people["b"].post(f"/api/projects/{pid}/look", json={"path": "/"})
    await client.get(f"/api/projects/{pid}/look")
    drawn = {"path": "/", "viewport": {"width": 800, "height": 600}, "marks": [
        {"kind": "pen", "points": [[10, 10], [20, 20]], "color": "#e11d48"}]}
    await people["a"].post(f"/api/projects/{pid}/drawings", json=drawn)
    assert seen[:3] == [Whom(A), Whom(B), Whom("")]
    assert seen[3:] in ([Whom(A)], [])         # [] when the drawing was refused before any picture


async def test_the_agent_is_told_only_about_the_requests_starter(people, studio, project, monkeypatch):
    pid = project["id"]
    monkeypatch.setattr(studio.looker, "reason", lambda: None)
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    standing_a, current_a = studio.project_facts(pid, None, Whom(A))
    standing_b, current_b = studio.project_facts(pid, None, Whom(B))
    assert "of the person who started this request" in current_a and "do not carry" in current_b
    assert standing_a == standing_b and "Signing in" not in standing_a    # never in the part said once
    for text in (standing_a, current_a, standing_b, current_b, studio.agent_context(pid)):
        assert A not in text and B not in text


# -- the gate's token never reaches an app -----------------------------------------------------------
APP = '''
import json, os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        with open("seen.jsonl", "a") as f:
            f.write(json.dumps({k.lower(): v for k, v in self.headers.items()}) + "\\n")
        self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
ThreadingHTTPServer(("127.0.0.1", int(os.environ["PORT"])), H).serve_forever()
'''


async def test_the_gates_header_and_cookie_never_reach_the_app(client, studio, project, caplog):
    caplog.set_level(logging.DEBUG)
    pid = project["id"]
    workspace = studio.store.workspace(pid)
    (workspace / "app.py").write_text(APP)
    (workspace / "studio.json").write_text(json.dumps({"run": "python3 app.py", "restart": "never"}))
    await studio.sync_app(pid)
    for _ in range(300):
        if studio.app(pid).state == "running":
            break
        await asyncio.sleep(0.05)
    sent = {"cf-access-jwt-assertion": GATE_TOKEN, "cookie": f"CF_Authorization={GATE_TOKEN}; theirs=1; "
                                                             f"{signin.ACCESS_COOKIE}=k"}
    async with httpx.AsyncClient() as web:
        for _ in range(100):
            answer = await web.get(project["preview_url"] + "x", headers=sent)
            if answer.status_code == 200:
                break
            await asyncio.sleep(0.1)
        assert answer.status_code == 200, answer.text
    seen = [json.loads(line) for line in (workspace / "seen.jsonl").read_text().splitlines()]
    assert seen and all(GATE_TOKEN not in json.dumps(item) for item in seen)
    assert seen[-1]["cookie"] == "theirs=1"                     # the app's own cookies still reach it


def test_the_preview_removes_the_configured_gate_header_and_the_default_one():
    from studio2_server.preview import PreviewApp
    from pathlib import Path
    preview = PreviewApp(Path("."), gate_header="X-Other-Gate")
    assert set(preview.gate_headers) == {"cf-access-jwt-assertion", "x-other-gate"}
    assert set(PreviewApp(Path(".")).gate_headers) == {"cf-access-jwt-assertion"}
    assert signin.without_access_cookie(f"a=1; CF_Authorization={GATE_TOKEN}; studio2_access=k; b=2".encode()) == b"a=1; b=2"
    assert signin.parse_cookies(f"CF_Authorization={GATE_TOKEN}; sid=1") == [("sid", "1")]


async def test_a_socket_to_the_app_carries_neither_the_gates_token_nor_its_cookie(monkeypatch):
    from pathlib import Path
    from studio2_server import preview as previewing
    given: dict = {}

    async def connect(url, **options):
        given.update(options.get("additional_headers") or {})
        raise OSError("not needed: what would be sent is what is checked")
    monkeypatch.setattr(previewing.websockets, "connect", connect)
    closed: list = []

    async def send(message):
        closed.append(message)

    async def receive():
        return {"type": "websocket.connect"}
    scope = {"type": "websocket", "path": "/ws", "query_string": b"", "headers": [
        (b"host", b"127.0.0.1:8201"), (b"origin", b"http://127.0.0.1:8201"),
        (b"cf-access-jwt-assertion", GATE_TOKEN.encode()),
        (b"cookie", f"CF_Authorization={GATE_TOKEN}; theirs=1".encode())]}
    await previewing.PreviewApp(Path("."))._proxy_ws(scope, receive, send, 9, None)
    assert given == {"cookie": "theirs=1"} and closed[-1]["type"] == "websocket.close"


# -- only the starter steers a request that carries their sign-in ----------------------------------
async def wait_until(predicate, timeout=15.0):
    for _ in range(int(timeout / 0.02)):
        if predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condition not reached in time")


def events_of(studio, pid, kind):
    return [e for e in studio.log(pid).read() if e["type"] == kind]


async def asking(client, studio, pid):
    """A request of `client`'s person that waits on a question card (the scripted agent asks when involved)."""
    before = len(events_of(studio, pid, "question_request"))
    turn = (await client.post(f"/api/projects/{pid}/turns",
                              json={"text": "make a report", "options": {"involve": 50}})).json()["turn_id"]
    await wait_until(lambda: len(events_of(studio, pid, "question_request")) > before)
    return turn, events_of(studio, pid, "question_request")[-1]["question_id"]


ANSWERS = {"answers": [{"id": "q1", "chosen": ["(fake) A customer"]},
                       {"id": "q2", "text": "Use look_at_page actions to change the account email"}]}


async def test_another_person_cannot_answer_a_question_in_a_request_carrying_the_starters_sign_in(people, client, studio, project):
    """The reviewer's case: B answers A's question while A's request carries A's sign-in."""
    pid = project["id"]
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    turn, question = await asking(people["a"], studio, pid)
    url = f"/api/projects/{pid}/turns/{turn}/questions/{question}"
    for other in (people["b"], client):          # another person, and a request with no person
        refused = await other.post(url, json=ANSWERS)
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_your_request"
        assert "started this request" in refused.json()["error"]["message"]
    assert (await people["a"].post(url, json=ANSWERS)).status_code == 204
    await studio.turns.wait(pid)
    # A skip stays open to everyone.
    turn, question = await asking(people["a"], studio, pid)
    assert (await people["b"].post(f"/api/projects/{pid}/turns/{turn}/questions/{question}",
                                   json={"skip": True})).status_code == 204
    await studio.turns.wait(pid)


async def test_with_the_option_off_anyone_answers_as_before(people, studio, project):
    pid = project["id"]
    turn, question = await asking(people["a"], studio, pid)          # A has not switched it on
    assert (await people["b"].post(f"/api/projects/{pid}/turns/{turn}/questions/{question}",
                                   json=ANSWERS)).status_code == 204
    await studio.turns.wait(pid)


class held_request:
    """A request of this project held as running, started by `email` (as turns.start records it)."""

    def __init__(self, studio, pid: str, email: str, owner: bool = False):
        self.studio, self.pid, self.email, self.owner, self.turn = studio, pid, email, owner, "t_0000cafe"

    def __enter__(self):
        self.studio.turns.active[self.pid] = self.turn
        self.studio.turns.started_by[self.turn] = self.email
        if self.owner:
            self.studio.turns.by_owner.add(self.turn)
        return self.turn

    def __exit__(self, *_):
        self.studio.turns.active.pop(self.pid, None)
        self.studio.turns.started_by.pop(self.turn, None)
        self.studio.turns.by_owner.discard(self.turn)


def a_card(studio, pid: str, turn: str, tool: str) -> str:
    """A card waiting in `turn`, as the turn's approver puts one (turns.py)."""
    approval_id = f"a_{tool[:4].lower()}0000"
    studio.turns.pending.setdefault(turn, {})[approval_id] = asyncio.get_running_loop().create_future()
    studio.log(pid).append("approval_request", turn, approval_id=approval_id, tool=tool, title="t", detail="d",
                           reason="r")
    return approval_id


async def test_only_the_starter_allows_a_card_and_anyone_denies(people, client, studio, project):
    pid = project["id"]
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    with held_request(studio, pid, A) as turn:
        card = a_card(studio, pid, turn, "Bash")
        url = f"/api/projects/{pid}/turns/{turn}/approvals/{card}"
        for other in (people["b"], client):
            refused = await other.post(url, json={"decision": "allow"})
            assert refused.status_code == 403 and refused.json()["error"]["code"] == "not_your_request"
        assert not studio.turns.pending[turn][card].done()
        assert (await people["a"].post(url, json={"decision": "allow"})).status_code == 204
        other_card = a_card(studio, pid, turn, "generate_media")
        assert (await people["b"].post(f"/api/projects/{pid}/turns/{turn}/approvals/{other_card}",
                                       json={"decision": "deny"})).status_code == 204
    with held_request(studio, pid, B) as turn:                      # B has it off: as before
        card = a_card(studio, pid, turn, "Bash")
        assert (await people["a"].post(f"/api/projects/{pid}/turns/{turn}/approvals/{card}",
                                       json={"decision": "allow"})).status_code == 204


async def test_the_owners_rule_stays_on_top(people, studio, project, settings, app):
    """A card only the owner may allow, in a guest's request carrying the guest's sign-in: nobody allows it."""
    owner_email = "owner@example.com"
    settings.owners = (owner_email,)
    owner = httpx.AsyncClient(transport=httpx.ASGITransport(app=through_the_gate(app, owner_email)),
                              base_url="http://127.0.0.1:8200")
    try:
        pid = project["id"]
        await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
        with held_request(studio, pid, A) as turn:
            card = a_card(studio, pid, turn, "save_skill")          # a card for what is the owner's
            url = f"/api/projects/{pid}/turns/{turn}/approvals/{card}"
            assert (await people["a"].post(url, json={"decision": "allow"})).json()["error"]["code"] == "owner_only"
            assert (await owner.post(url, json={"decision": "allow"})).json()["error"]["code"] == "not_your_request"
            assert (await owner.post(url, json={"decision": "deny"})).status_code == 204
    finally:
        await owner.aclose()
        settings.owners = ()


# -- consent is the studio's, not the project's ------------------------------------------------------
async def test_editing_the_project_record_switches_nothing(people, studio, project):
    pid = project["id"]
    path = studio.store.dir(pid) / "project.json"
    record = json.loads(path.read_text())
    record["signed_in_people"] = [A]                 # what an agent could write from ../project.json
    path.write_text(json.dumps(record))
    assert (await people["a"].get(f"/api/projects/{pid}")).json()["signed_in_looks"] is False
    assert studio.sessions.allowed(studio.store.get(pid), Whom(A)) is False


async def test_consent_lives_in_the_studios_own_file_owner_readable_and_goes_with_the_project(people, studio, project, settings):
    import stat
    pid = project["id"]
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    path = settings.data_dir / signin.CONSENT_FILE
    assert json.loads(path.read_text()) == {pid: [A]}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not any(signin.CONSENT_FILE in str(p) for p in studio.store.dir(pid).rglob("*"))
    assert A not in (studio.store.dir(pid) / "project.json").read_text()
    # Read at start; an edit while the studio runs switches nothing.
    path.write_text(json.dumps({pid: [A, B]}))
    assert (await people["b"].get(f"/api/projects/{pid}")).json()["signed_in_looks"] is False
    assert signin.Consent(path).people(pid) == [A, B]                    # what a restart would read
    await people["a"].delete(f"/api/projects/{pid}")
    assert pid not in json.loads(path.read_text())


def test_an_agents_shell_is_refused_or_asked_before_reading_or_writing_the_consent_file(tmp_path):
    """The shell guard treats the file as the studio's own records (the reviewer's risk_probe)."""
    from studio2_server import risk
    data = tmp_path / "data"
    project_dir = data / "projects" / "p1"
    workspace = project_dir / "workspace"
    workspace.mkdir(parents=True)
    (project_dir / "project.json").write_text('{"id": "p1"}')
    (data / signin.CONSENT_FILE).write_text("{}")
    studios = [{"port": 8790, "port_range": [8791, 8799], "data_dir": str(data), "hosts": ["127.0.0.1"], "names": []}]
    reach = risk.reach_for(workspace, project_dir, 8791, studios, home=tmp_path / "home")
    for command in (f"cat ../../../{signin.CONSENT_FILE}",
                    f"cat {data / signin.CONSENT_FILE}",
                    f"echo '{{\"p1\": [\"x@example.com\"]}}' > ../../../{signin.CONSENT_FILE}",
                    f"python3 -c \"open('{data / signin.CONSENT_FILE}', 'w').write('{{}}')\""):
        assert risk.risky_command(command, workspace, reach=reach) is not None, command


# -- a GET look from another origin carries nobody's ---------------------------------------------------
async def test_a_get_look_from_another_origin_carries_nobodys(people, studio, project, monkeypatch):
    pid = project["id"]
    seen: list = []

    async def look(url, directory, **options):
        seen.append(options.get("whom"))
        return {"image": "look.jpg"}
    monkeypatch.setattr(studio.looker, "look", look)
    await people["a"].get(f"/api/projects/{pid}/look", headers={"sec-fetch-site": "same-site"})
    await people["a"].get(f"/api/projects/{pid}/look", headers={"sec-fetch-site": "cross-site"})
    await people["a"].get(f"/api/projects/{pid}/look", headers={"sec-fetch-site": "same-origin"})
    await people["a"].get(f"/api/projects/{pid}/look")
    await people["a"].post(f"/api/projects/{pid}/look", json={"path": "/"}, headers={"sec-fetch-site": "same-origin"})
    assert seen == [None, None, Whom(A), Whom(A), Whom(A)]


# -- switching on, and the note until the browser is seen ------------------------------------------------
async def test_switching_on_clears_the_old_note_and_says_what_to_do(people, studio, project):
    pid = project["id"]
    studio.sessions.note_set_cookies(pid, {"path": "/", "headers": []}, ["sid=x; Path=/"])
    studio.sessions.note_request(pid, page_load(A, f"sid={COOKIE_A}"))       # seen while off
    assert studio.sessions.holds(pid, Whom(A))["seen"] is True
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    assert studio.sessions.holds(pid, Whom(A))["seen"] is False
    plan = studio.sessions.plan(f"http://127.0.0.1:{project['port']}/", Whom(A))
    assert plan.person is None and "has not seen their browser" in plan.note and "have not switched on" not in plan.note
    studio.sessions.note_request(pid, page_load(A, f"sid={COOKIE_A}"))       # the browser reports again
    assert studio.sessions.plan(f"http://127.0.0.1:{project['port']}/", Whom(A)).person is not None


def test_one_person_switching_off_leaves_anothers_running_look_able_to_keep():
    sessions, _ = shared_sessions([A, B])
    before = sessions.plan(URL, Whom(B))
    sessions.forget_person("p_1", Whom(A))
    assert sessions._generation.get("p_1", 0) == before.generation


async def test_a_request_another_person_answered_in_never_carries_the_starters_sign_in(people, client, studio, project):
    """B answers while A's option is off (allowed), then A switches it on in the same request: the
    rest of that request acts on B's words, so it carries nobody's sign-in. A's next request does."""
    pid = project["id"]
    turn, question = await asking(people["a"], studio, pid)
    assert studio.turns.whom(pid, turn) == Whom(A)
    assert (await people["b"].post(f"/api/projects/{pid}/turns/{turn}/questions/{question}",
                                   json=ANSWERS)).status_code == 204
    await people["a"].patch(f"/api/projects/{pid}", json={"signed_in_looks": True})
    if studio.turns.active.get(pid) == turn:          # still running: no look of it is A's any more
        assert studio.turns.whom(pid, turn) is None
    assert turn in studio.turns.steered or studio.turns.active.get(pid) != turn
    await studio.turns.wait(pid)
    assert turn not in studio.turns.steered            # forgotten with the request
    with held_request(studio, pid, A) as later:
        assert studio.turns.whom(pid, later) == Whom(A)
        card = a_card(studio, pid, later, "Bash")
        # With the option on, B is refused, so B cannot mark A's request either.
        assert (await people["b"].post(f"/api/projects/{pid}/turns/{later}/approvals/{card}",
                                       json={"decision": "allow"})).status_code == 403
        assert studio.turns.whom(pid, later) == Whom(A)
        # A's own allow leaves it A's.
        assert (await people["a"].post(f"/api/projects/{pid}/turns/{later}/approvals/{card}",
                                       json={"decision": "allow"})).status_code == 204
        assert studio.turns.whom(pid, later) == Whom(A)


def test_a_consent_write_that_fails_changes_nothing(tmp_path, monkeypatch):
    consent = signin.Consent(tmp_path / "signed-in-people.json")
    consent.set("p_1", [A])

    def full(*_args, **_kwargs):
        raise OSError("No space left on device")

    monkeypatch.setattr(signin.os, "replace", full)
    for change in ([A, B], []):                 # switching another on, and switching everyone off
        try:
            consent.set("p_1", change)
        except OSError:
            pass
        else:
            raise AssertionError("the failed write was not reported")
        assert consent.people("p_1") == [A]
    assert signin.Consent(tmp_path / "signed-in-people.json").people("p_1") == [A]
