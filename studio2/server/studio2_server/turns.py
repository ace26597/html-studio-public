"""Turn runner: one agent turn per project at a time, Stop by task cancellation."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import html
import json
import logging
import re
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING

from . import drawing, effort, nextsteps, questions, tools
from .check import check_page
from .filecheck import NOT_FOUND_WHY, PLACEHOLDER_WHY, check_file, linked_files
from .config import now_iso
from .costs import (AGENT_PRICED, GATEWAY_KIND, SELF_PRICED, add_counts, per_turn, sum_counts, take_auxiliary,
                    turn_models)
from . import workspace as ws
from .harness import TurnRequest, empty_usage
from .session import Whom
from .store import ProjectNotFound

if TYPE_CHECKING:
    from .studio import Studio

log = logging.getLogger("studio2")
INPUT_CAP, SUMMARY_CAP = 8_000, 4_000
# Cards for what only a shared studio's owner may do, whoever started the request (CONTRACT.md).
OWNER_CARDS = frozenset({"save_skill", "save_template", "ship_recipe", "make_live"})


def suggested_name(text: str, workspace) -> str | None:
    """A name to offer for a project still called "Untitled" after a request: the page's own title
    when the agent gave it one, else the first words of the request. No model call."""
    try:
        page = (Path(workspace) / "index.html").read_text("utf-8", "replace")[:20_000]
    except OSError:
        page = ""
    found = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
    title = " ".join(html.unescape(re.sub(r"<[^>]+>", "", found.group(1))).split()) if found else ""
    if title and title.lower() != "untitled":
        return title[:80].rstrip()
    said = " ".join(text.split())
    short = " ".join(said.split()[:8])[:60].rstrip(" .,;:!?")
    return (short + ("…" if len(short) < len(said.rstrip(" .,;:!?")) else "")) or None


class TurnRunning(Exception):
    pass


class QueueFull(Exception):
    """A project of a shared studio holds as many waiting messages as it may (TurnRunner.QUEUE_CAP)."""
    def __init__(self, waiting: int, cap: int):
        super().__init__(f"{waiting} messages waiting, at most {cap}")
        self.waiting, self.cap = waiting, cap


class StudioBusy(Exception):
    """As many requests run in this studio as it allows (Settings.max_turns)."""
    def __init__(self, running: int, limit: int):
        super().__init__(f"{running} of {limit} requests running")
        self.running, self.limit = running, limit


def _clip(text: str, limit: int) -> str:
    raw = text.encode("utf-8")
    return text if len(raw) <= limit else raw[:limit - 20].decode("utf-8", "ignore") + "… [truncated]"


def cap_input(value, limit: int = INPUT_CAP):
    """Keep a tool input under the contract's 8 KB, trimming long strings first."""
    size = lambda v: len(json.dumps(v, ensure_ascii=False, default=str).encode("utf-8"))  # noqa: E731
    if size(value) <= limit:
        return value
    if isinstance(value, dict):
        slim = {k: _clip(v, 1_000) if isinstance(v, str) else v for k, v in value.items()}
        if size(slim) <= limit:
            return slim
    return {"truncated": _clip(json.dumps(value, ensure_ascii=False, default=str), limit - 200)}


def _page_file(workspace: Path, url_path: str) -> str:
    """" (file: index.html)" for a page that is a file in the project; for a page the project's
    own app renders there is no such file, and saying nothing beats naming a wrong one."""
    try:
        rel = ws.page_to_file(workspace, url_path)
        if (workspace / rel).is_file():
            return f" (file: {rel})"
    except Exception:  # noqa: BLE001 - an odd path only loses the hint
        pass
    return " (rendered by the project's app; find the source that produces this element)"


def compose_prompt(text: str, selection: dict | None, changed: list[dict], workspace,
                   attachments: list[str] | None = None, context: str = "",
                   options: dict | None = None) -> str:
    parts = [text.strip()]
    if context:
        # The facts that can change between requests ride in the message; what stays the same is in
        # the system prompt (CONTRACT.md, "What the agent is told once, and what with each message").
        parts.append(f"<studio-project>\n{context}\n</studio-project>")
    if said := effort.block(options):   # standard without verify adds nothing
        parts.append(said)
    drawings = [(path, drawn) for path in attachments or [] if (drawn := drawing.load(workspace, path))]
    for path, drawn in drawings:
        parts.append(drawing.describe(drawn, ws.page_to_file(workspace, drawn.get("path") or "/"), path))
    skip = {path for path, _d in drawings} | {i["path"] for _p, d in drawings for i in d.get("images") or []}
    attachments = [path for path in attachments or [] if path not in skip]
    if attachments:
        listing = "\n".join(f"- {path}" for path in attachments)
        parts.append(
            "<studio-attachments>\n"
            "The user attached these files to this message. They are in the project folder; open each "
            "one before you answer (the Read tool shows images and PDFs as well as text):\n"
            f"{listing}\n"
            "</studio-attachments>")
    if selection:
        parts.append(
            "<studio-selection>\n"
            "The user selected one element in the live preview. This request is about that element; "
            "change only it unless the request clearly says otherwise.\n"
            f"Page: {selection.get('path') or '/'}{_page_file(workspace, selection.get('path') or '/')}\n"
            f"CSS selector: {selection.get('selector', '')}\n"
            f"Tag: {selection.get('tag', '')}\n"
            + (f"Source (reported by the app's development build; trust it over a text search): "
               f"{selection['source']}\n" if selection.get("source") else "")
            + f"Text: {selection.get('text', '')}\n"
            f"HTML:\n{selection.get('html', '')}\n"
            "</studio-selection>")
    if changed:
        listing = "\n".join(f"- {item['path']} ({item['status']})" for item in changed[:50])
        parts.append(
            "<studio-user-changes>\n"
            "Since your last turn the user changed these project files directly (inline text edits, "
            "the file panel, uploads or restoring an older version). Re-read them before you edit "
            "and keep the user's changes:\n"
            f"{listing}\n"
            "</studio-user-changes>")
    return "\n\n".join(parts)


class TurnRunner:
    def __init__(self, studio: "Studio"):
        self.studio = studio
        self.active: dict[str, str] = {}            # project id → running turn id
        self.tasks: dict[str, asyncio.Task] = {}
        self.cancellable: set[str] = set()          # turns still inside the harness, not yet stopped
        self.stopped_with: dict[str, set[str]] = {}   # turn id → the queued ids waiting when Stop was pressed
        self.late_stop: set[str] = set()            # turns stopped after the agent's part had ended
        self.announced: set[str] = set()            # turns whose turn_finished is written
        self.followed: set[str] = set()             # turns whose ending has dealt with the queue
        self.harness_tasks: dict[str, asyncio.Task] = {}
        self.queue: dict[str, list[dict]] = {}      # project id → messages waiting for the running turn
        self.queued_count = 0                       # orders queued messages over all projects (start_waiting)
        self.waiting_since: dict[str, float] = {}   # turn id → when its first open card began to wait
        self.pending: dict[str, dict[str, asyncio.Future]] = {}  # turn id → approval id → answer
        self.verified: set[str] = set()             # turns that called report_verification
        self.checked_pages: dict[str, list[str]] = {}   # turn id → pages check_page ran on in it
        self.checked_files: dict[str, list[str]] = {}   # turn id → files check_file ran on in it
        self.reports: dict[str, dict] = {}          # turn id → {failed} of its last report_verification
        self.proposed: dict[str, list[dict]] = {}   # turn id → the agent's suggest_next_steps, cleaned
        self.options: dict[str, dict] = {}          # turn id → the cleaned options it runs with
        self.planned: set[str] = set()              # turns in which a plan card was shown
        self.reminded: set[str] = set()             # turns whose first file change was held back for a plan
        self.by_owner: set[str] = set()             # turns a request of the studio's owner started
        # turn id → the email the gate signed its starter in with ("" when none): whose app sign-in
        # its looks may carry (session.py). Never in an event or anything the agent is told.
        self.started_by: dict[str, str] = {}
        # Turns in which someone other than the starter answered a question or allowed a card: their
        # looks carry nobody's sign-in from then on, also when the starter switches the option on later.
        self.steered: set[str] = set()
        self.asking: dict[str, dict[str, dict]] = {}    # turn id → question id → {future, questions}
        self.asked: dict[str, int] = {}             # turn id → how many times ask_person has asked in it
        self.no_more_asks: set[str] = set()         # turns in which the person skipped the questions
        self.guarded: set[str] = set()              # waiting approvals for what an agent may not reach

    def start(self, project: dict, text: str, selection: dict | None,
              connection_id: str | None, model: str | None,
              attachments: list[str] | None = None, queued_id: str | None = None,
              options: dict | None = None, owner: bool = False, person: str = "") -> str:
        """Accept a turn. Synchronous on purpose: no await between the check and the claim.
        `person`: the email the gate signed the request in with, "" when none."""
        studio, pid = self.studio, project["id"]
        if pid in studio.deleting:      # its folder is about to go to the trash
            raise ProjectNotFound(pid)
        if pid in self.active:
            raise TurnRunning(pid)
        if pid in studio.ships.running:   # a ship works from the saved version; nothing may change under it
            from .ship import ShipRunning
            raise ShipRunning(pid)
        self.check_room(owner)
        wanted = connection_id or project.get("connection")
        connection, other = studio.registry.usable(wanted, owner)
        if other:       # a guest where the owner left the plan: another connection, for this request only
            model = connection["default_model"]
        else:
            if not model and connection["id"] == project.get("connection"):
                model = project.get("model")
            model = model or connection["default_model"]
        turn_id = "t_" + secrets.token_hex(4)
        self.active[pid] = turn_id
        if owner:       # who started it, for what belongs to a shared studio's owner (save_skill)
            self.by_owner.add(turn_id)
        self.started_by[turn_id] = person if isinstance(person, str) else ""
        if other:       # the project's remembered choice stays the project's
            studio.store.update(pid, running_turn=turn_id)
        else:
            studio.store.update(pid, running_turn=turn_id, connection=connection["id"], model=model)
        attachments = list(attachments or [])
        options = effort.clean(options)
        studio.log(pid).append("turn_started", turn_id, text=text, selection=selection,
                               connection=connection["id"], model=model, attachments=attachments,
                               queued_id=queued_id, options=options)
        if other:
            studio.log(pid).append("notice", turn_id, level="info",
                                   message=f"This request ran on {model or connection['label']}: "
                                           "the Claude plan is this studio's owner's.")
        studio.watch(pid)
        self.cancellable.add(turn_id)
        self.tasks[pid] = asyncio.create_task(
            self._run(pid, turn_id, text, selection, connection, model, attachments, options))
        return turn_id

    # -- how many run at once (CONTRACT.md, "Room for a few requests at once") ----------------
    @property
    def limit(self) -> int:
        return max(0, int(self.studio.settings.max_turns or 0))

    QUEUE_CAP = 20          # waiting messages one project of a shared studio may hold
    WAIT_GRACE = 300.0      # seconds a request may wait for the person before it stops taking room

    def waiting_long(self) -> set[str]:
        """Running turns that have waited for the person (a card) longer than WAIT_GRACE."""
        now = time.monotonic()
        return {turn for turn, since in self.waiting_since.items()
                if turn in self.active.values() and now - since >= self.WAIT_GRACE}

    def counted(self) -> int:
        """Running turns that take room: all but those waiting long for the person."""
        return len(self.active) - len(self.waiting_long())

    def full(self) -> bool:
        return bool(self.limit) and self.counted() >= self.limit

    def exempt(self, owner: bool) -> bool:
        """On a shared studio the limit holds guests back, never its owner (CONTRACT.md, "Room for a few
        requests at once"). A studio that is not shared: everyone is its owner, and the limit is for all."""
        return bool(self.studio.settings.shared) and owner is True

    def room_for(self, owner: bool = False) -> bool:
        return self.exempt(owner) or not self.full()

    def check_room(self, owner: bool = False) -> None:
        """Raise StudioBusy when one more request would go over the studio's limit."""
        if not self.room_for(owner):
            raise StudioBusy(self.counted(), self.limit)

    def should_queue(self, pid: str, owner: bool, asked: bool) -> bool:
        """Whether a new message to this project waits in its queue instead of starting now."""
        waiting = self.queue.get(pid) or []
        if self.exempt(owner):     # the owner waits only for its own project, and only behind its own messages
            ahead = any(item.get("owner") is True for item in waiting)
            return pid in self.active or pid in self.studio.ships.running or ahead
        busy = pid in self.active or pid in self.studio.ships.running or self.full() or bool(waiting)
        return (asked or bool(waiting)) and busy

    def _wait_begins(self, turn_id: str) -> None:
        """A card waits for the person. After WAIT_GRACE the turn stops taking room, and what is queued may start."""
        if turn_id in self.waiting_since:
            return
        self.waiting_since[turn_id] = time.monotonic()
        def room() -> None:
            with contextlib.suppress(Exception):
                self.start_waiting()
        asyncio.get_running_loop().call_later(self.WAIT_GRACE + 0.05, room)

    def _wait_ends(self, turn_id: str) -> None:
        """No card of this turn waits any more: it takes room again."""
        if not self.pending.get(turn_id) and not self.asking.get(turn_id):
            self.waiting_since.pop(turn_id, None)

    def start_waiting(self) -> None:
        """Start what is queued in projects with no request running, over all projects, while there is
        room: a shared studio's owner first (with or without room), then oldest first. A project's own
        follow-up waits behind a message queued earlier elsewhere."""
        while True:
            full = self.full()
            ready = [(0 if self.exempt(items[0].get("owner") is True) else 1, items[0]["seq"], pid)
                     for pid, items in self.queue.items()
                     if items and pid not in self.active and pid not in self.studio.ships.running]
            ready = [entry for entry in ready if entry[0] == 0 or not full]
            if not ready:
                return
            self._start_next(min(ready)[2])     # starts it, or takes out what cannot start (and says so)

    # -- queued follow-ups ------------------------------------------------------------------
    def enqueue(self, project: dict, text: str, selection: dict | None, connection_id: str | None,
                model: str | None, attachments: list[str] | None = None, options: dict | None = None,
                owner: bool = False, person: str = "") -> str:
        pid = project["id"]
        if pid in self.studio.deleting:
            raise ProjectNotFound(pid)
        waiting = self.queue.setdefault(pid, [])
        if self.studio.settings.shared and len(waiting) >= self.QUEUE_CAP:
            raise QueueFull(len(waiting), self.QUEUE_CAP)
        self.queued_count += 1
        item = {"queued_id": "q_" + secrets.token_hex(4), "text": text, "selection": selection,
                "attachments": list(attachments or []), "connection": connection_id, "model": model,
                "options": effort.clean(options)}
        # Who sent it is kept beside the message, not in its event: a guest's stays a guest's when it runs,
        # and only a message the studio knows is the owner's runs as the owner's.
        kept = {**item, "seq": self.queued_count, "owner": owner is True,
                "person": person if isinstance(person, str) else ""}
        if self.exempt(owner):     # the owner's messages go before guests', each keeping its own order
            at = next((i for i, other in enumerate(waiting) if other.get("owner") is not True), len(waiting))
            waiting.insert(at, kept)
        else:
            waiting.append(kept)
        self.studio.log(pid).append("turn_queued", None, **item)
        return item["queued_id"]

    def unqueue(self, project_id: str, queued_id: str, reason: str = "cancelled") -> None:
        waiting = self.queue.get(project_id, [])
        for item in waiting:
            if item["queued_id"] == queued_id:
                waiting.remove(item)
                self.studio.log(project_id).append("turn_unqueued", None, queued_id=queued_id, reason=reason,
                                                   text=item.get("text") or "")
                return

    def _start_next(self, pid: str) -> None:
        waiting = self.queue.get(pid, [])
        if pid in self.studio.ships.running:   # they run when the ship ends
            return
        if pid in self.studio.deleting:
            waiting.clear()
            return
        while waiting and pid not in self.active:
            if not self.room_for(waiting[0].get("owner") is True):   # no room: it waits for any request to end
                return
            item = waiting.pop(0)
            try:
                self.start(self.studio.store.get(pid), item["text"], item["selection"], item["connection"],
                           item["model"], item["attachments"], item["queued_id"], item.get("options"),
                           owner=item.get("owner") is True, person=item.get("person") or "")
            except ProjectNotFound:
                waiting.clear()
            except Exception:  # e.g. its connection was removed meanwhile
                log.exception("Queued message %s could not start", item["queued_id"])
                # Its own reason, not `cancelled` (the person removed it): the thread says so and offers it back.
                self.studio.log(pid).append("turn_unqueued", None, queued_id=item["queued_id"], reason="not_started",
                                            text=item.get("text") or "")

    # -- approvals --------------------------------------------------------------------------
    def is_guarded(self, approval_id: str) -> bool:
        return approval_id in self.guarded

    def card_needs_owner(self, turn_id: str, approval_id: str, tool: str | None) -> bool:
        """On a shared studio only its owner may allow this card (CONTRACT.md, "Cards that need the owner")."""
        return self.is_guarded(approval_id) or turn_id in self.by_owner or tool in OWNER_CARDS

    def answer(self, turn_id: str, approval_id: str, decision: str) -> bool:
        """The user's answer. → False when that approval is not waiting."""
        future = self.pending.get(turn_id, {}).get(approval_id)
        if future is None or future.done():
            return False
        future.set_result(decision == "allow")
        return True

    def _approver(self, pid: str, turn_id: str):
        events = self.studio.log(pid)

        async def approve(tool: str, title: str, detail: str, reason: str, always: bool = False,
                          detail_limit: int | None = None, skill: dict | None = None,
                          guarded: bool = False) -> bool:
            # `always`: something that spends the person's money asks even in a project set to "allow".
            # `detail_limit`: characters to keep when the person must see the whole text to decide.
            if not always and self.studio.store.get(pid).get("approvals", "ask") == "allow":
                return True
            approval_id = "a_" + secrets.token_hex(4)
            future = asyncio.get_running_loop().create_future()
            self.pending.setdefault(turn_id, {})[approval_id] = future
            if guarded:     # what an agent may not reach: on a shared studio only the owner may allow it
                self.guarded.add(approval_id)
            # The server decides which cards a guest may not allow; the interface only shows it.
            owner_only = bool(self.studio.settings.shared) and self.card_needs_owner(turn_id, approval_id, tool)
            events.append("approval_request", turn_id, approval_id=approval_id, tool=tool, title=title,
                          detail=detail[:detail_limit] if detail_limit else _clip(detail, 4_000), reason=reason,
                          **({"skill": skill} if skill is not None else {}),
                          **({"guarded": True} if guarded else {}),
                          **({"owner_only": True} if owner_only else {}))
            self._wait_begins(turn_id)
            try:
                allowed = await future  # cancelled when the turn ends first; _close_approvals announces that
            finally:
                self.guarded.discard(approval_id)
            if self.pending.get(turn_id, {}).pop(approval_id, None) is not None:
                events.append("approval_resolved", turn_id, approval_id=approval_id,
                              decision="allow" if allowed else "deny", by="user")
            self._wait_ends(turn_id)
            return allowed

        return approve

    def _close_approvals(self, pid: str, turn_id: str) -> None:
        for approval_id, future in self.pending.pop(turn_id, {}).items():
            if not future.done():
                future.cancel()
            self.studio.log(pid).append("approval_resolved", turn_id, approval_id=approval_id,
                                        decision="deny", by="turn_end")

    # -- the agent's cards (CONTRACT.md, "How much to involve the person") -------------------
    async def ask_person(self, pid: str, args: dict) -> dict:
        """The tool `ask_person`: one card, then wait for the person → what the agent is told.
        Raises questions.QuestionsError when it does not ask (its message says what to do instead)."""
        turn_id = self.active.get(pid)
        if turn_id is None:
            raise questions.QuestionsError(questions.NOBODY)
        allowed = effort.INVOLVE_CARDS.get((self.options.get(turn_id) or {}).get("involve") or 0, 0)
        if not allowed:
            raise questions.QuestionsError(questions.OFF)
        if turn_id in self.no_more_asks:
            raise questions.QuestionsError(questions.SKIPPED_BEFORE)
        if self.asked.get(turn_id, 0) >= allowed:     # the stop caps the cards (1, 2, 4, 12)
            raise questions.QuestionsError(questions.TOO_MANY)
        card = questions.clean(args, self.studio.store.workspace(pid))
        asked, cut = card.pop("questions"), card.pop("cut")
        if card["kind"] == "plan":
            self.planned.add(turn_id)
        self.asked[turn_id] = self.asked.get(turn_id, 0) + 1
        question_id = "k_" + secrets.token_hex(4)
        future = asyncio.get_running_loop().create_future()
        self.asking.setdefault(turn_id, {})[question_id] = {"future": future, "questions": asked}
        events = self.studio.log(pid)
        events.append("question_request", turn_id, question_id=question_id, questions=asked, **card)
        self._wait_begins(turn_id)
        answers = await future      # cancelled when the turn ends first; _close_questions announces that
        if self.asking.get(turn_id, {}).pop(question_id, None) is not None:
            events.append("question_resolved", turn_id, question_id=question_id, by="user",
                          skipped=answers is None, answers=answers or [])
        self._wait_ends(turn_id)
        return questions.result(asked, answers, cut, max(0, allowed - self.asked.get(turn_id, 0)))

    def plan_due(self, turn_id: str) -> str | None:
        """At 75 and above: what to tell the agent instead of making the first file change of a request
        that has shown no plan card (CONTRACT.md, "The plan is not forgotten"). Once per request;
        None when the change may go ahead."""
        stop = (self.options.get(turn_id) or {}).get("involve") or 0
        if stop < 75 or turn_id in self.planned or turn_id in self.no_more_asks or turn_id in self.reminded:
            return None
        if self.asked.get(turn_id, 0) >= effort.INVOLVE_CARDS.get(stop, 0):     # no card left to show it on
            return None
        self.reminded.add(turn_id)
        return questions.PLAN_FIRST.format(stop=stop)

    def reply(self, turn_id: str, question_id: str, body) -> bool:
        """The person's answers (or skip). → False when that question is not waiting. Raises
        questions.QuestionsError when the answers are not ones the card could have sent."""
        waiting = self.asking.get(turn_id, {}).get(question_id)
        if waiting is None or waiting["future"].done():
            return False
        answers = questions.check(waiting["questions"], body)
        if answers is None:     # said here, not when the waiting call wakes: nothing may ask in between
            self.no_more_asks.add(turn_id)
        waiting["future"].set_result(answers)
        return True

    def _close_questions(self, pid: str, turn_id: str) -> None:
        for question_id, waiting in self.asking.pop(turn_id, {}).items():
            future = waiting["future"]
            if future.done() and not future.cancelled():
                # Answered in the instant the turn ended, before the waiting call woke: the record
                # still says what the person sent (they were told it was taken).
                answers = future.result()
                self.studio.log(pid).append("question_resolved", turn_id, question_id=question_id, by="user",
                                            skipped=answers is None, answers=answers or [])
                continue
            future.cancel()
            self.studio.log(pid).append("question_resolved", turn_id, question_id=question_id,
                                        by="turn_end", skipped=True, answers=[])

    def stop(self, project_id: str, turn_id: str) -> None:
        """Idempotent: cancels the harness once; later calls and unknown turns are no-ops."""
        if self.active.get(project_id) != turn_id:
            return
        # What was waiting at this moment is what the Stop clears; a message sent after it is kept.
        self.stopped_with.setdefault(turn_id, {item["queued_id"] for item in self.queue.get(project_id, [])})
        inner = self.harness_tasks.get(turn_id)
        if turn_id in self.cancellable and not (inner is not None and inner.done()):
            self.cancellable.discard(turn_id)
            # Only the harness call is cancelled, never the turn's own task: a task cancelled
            # before its first step would end without recording `turn_finished`.
            if inner is not None:
                inner.cancel()
        else:
            # The agent's part is over and the studio is finishing (saving, restarting the app,
            # looking at the page). Nothing is left to cancel, but the person said stop: the turn
            # ends stopped and nothing that would follow it by itself runs (CONTRACT.md).
            self.cancellable.discard(turn_id)
            self.late_stop.add(turn_id)

    async def stop_all(self) -> None:
        for pid, turn_id in list(self.active.items()):
            self.stop(pid, turn_id)
        await asyncio.gather(*list(self.tasks.values()), return_exceptions=True)

    async def wait(self, project_id: str) -> None:
        task = self.tasks.get(project_id)
        if task:
            await asyncio.gather(task, return_exceptions=True)

    RECHECK_PAGES, RECHECK_FILES, RECHECK_PROBLEMS = 10, 10, 40

    async def _recheck(self, pid: str, turn_id: str, workspace: Path) -> int:
        """After a reported verification: the page check once more, on index.html and every page
        check_page ran on in this request, and the file check on every file check_file ran on and
        every Office or PDF file index.html links or frames → one `verification_recheck` event
        (CONTRACT.md). → how many problems it found (0 when there was nothing to check)."""
        pages: list[str] = []
        for page in ["index.html", *self.checked_pages.get(turn_id, [])]:
            if page not in pages and (workspace / page).is_file():
                pages.append(page)
        files: list[str] = []
        try:
            shown = await asyncio.to_thread(linked_files, workspace, "index.html")
        except Exception:  # noqa: BLE001 - the files the request checked are still re-checked
            log.exception("Could not read the files index.html shows")
            shown = []
        for name in [*self.checked_files.get(turn_id, []), *shown]:
            if name not in files and (workspace / name).is_file():
                files.append(name)
        if not pages and not files:
            return 0
        summaries, problems, file_problems = [], [], []
        for page in pages[:self.RECHECK_PAGES]:
            try:
                result = await asyncio.to_thread(check_page, workspace, page, False)
            except Exception as exc:  # noqa: BLE001 - said on the card, never a silent pass
                summaries.append({"page": page, "kind": "page", "checked": 0, "verified": 0, "derived": 0, "failed": 0,
                                  "cited_not_listed": 0, "source_list": False, "error": effort._cut(str(exc), 300)})
                continue
            summary = result["summary"]
            summaries.append({"page": page, "kind": "page", "checked": len(result["items"]),
                              "verified": summary["verified"], "derived": summary["derived"],
                              "failed": summary["failed"], "cited_not_listed": summary["cited_not_listed"],
                              "source_list": result["source_list"], "error": None})
            for item in result["items"]:
                if item["status"] == "failed":
                    problems.append({"page": page, "kind": "page",
                                     "what": effort._cut(item["text"] or f"Item {item['n']}", 200),
                                     "where": effort._cut(item.get("where") or "", 200),
                                     "why": effort._cut(item.get("reason") or "", 300)})
            for source_id in result["not_listed"]:
                problems.append({"page": page, "kind": "page", "what": f"Source {source_id}", "where": "",
                                 "why": "Cited on the page but has no entry in the page's source list."})
        for name in files[:self.RECHECK_FILES]:
            try:
                result = await asyncio.to_thread(check_file, workspace, name, False)
                error = result["error"]
            except Exception as exc:  # noqa: BLE001 - said on the card, never a silent pass
                result, error = None, str(exc)
            summary = result["summary"] if result else {}
            summaries.append({"page": name, "kind": "file", "checked": summary.get("figures", 0),
                              "verified": summary.get("found", 0), "derived": summary.get("derived", 0),
                              "failed": summary.get("not_found", 0), "cited_not_listed": 0, "source_list": False,
                              "found": summary.get("found", 0), "not_found": summary.get("not_found", 0),
                              "rounded": summary.get("rounded", 0),
                              "error": effort._cut(error, 300) if error else None})
            if error:
                continue
            for item in result["items"]:
                if item["status"] == "not_found":
                    file_problems.append({"page": name, "kind": "file", "what": effort._cut(item["text"], 200),
                                          "where": effort._cut(item["where"], 200), "why": NOT_FOUND_WHY})
            for item in result.get("placeholders") or []:
                file_problems.append({"page": name, "kind": "file", "what": effort._cut(item["text"], 200),
                                      "where": effort._cut(item["where"], 200), "why": PLACEHOLDER_WHY})
        problems += file_problems
        kept = problems[:self.RECHECK_PROBLEMS]
        read = any(summary["error"] is None for summary in summaries)
        # Past the caps nothing is read, and the event says so: a clean card must not hide them.
        skipped = pages[self.RECHECK_PAGES:] + files[self.RECHECK_FILES:]
        self.studio.log(pid).append("verification_recheck", turn_id, pages=summaries, problems=kept,
                                    problems_total=len(problems), problems_cut=len(problems) - len(kept),
                                    not_rechecked=skipped, agrees=read and not problems and not skipped)
        return len(problems)

    async def _run(self, pid: str, turn_id: str, *args) -> None:
        """One turn, and whatever raises in it or in its ending, the project is released: a turn
        left in `active` would refuse every later message until the studio restarts."""
        me, failure = asyncio.current_task(), None
        try:
            await self._turn(pid, turn_id, *args)
        except Exception as exc:  # noqa: BLE001 - e.g. a full disk, or the project's folder went away under it
            log.exception("Turn %s did not end cleanly", turn_id)
            failure = exc
        finally:
            ours = self.active.get(pid) == turn_id      # a queued follow-up may already hold the project
            if ours:
                self.active.pop(pid, None)
                self.studio.approvers.pop(pid, None)
            if self.tasks.get(pid) is me:
                self.tasks.pop(pid, None)
            for held in (self.cancellable, self.late_stop, self.verified, self.no_more_asks, self.by_owner,
                         self.planned, self.reminded, self.steered):
                held.discard(turn_id)
            for held in (self.harness_tasks, self.checked_pages, self.checked_files, self.reports, self.proposed,
                         self.options, self.asked, self.waiting_since, self.started_by):
                held.pop(turn_id, None)
            for waiting in self.asking.pop(turn_id, {}).values():
                if not waiting["future"].done():
                    waiting["future"].cancel()
            for future in self.pending.pop(turn_id, {}).values():
                if not future.done():
                    future.cancel()
            if ours:
                try:
                    if self.studio.store.get(pid).get("running_turn") == turn_id:
                        self.studio.store.update(pid, running_turn=None)
                except Exception:  # noqa: BLE001 - the project is gone; there is no record to clear
                    pass
            if turn_id not in self.announced:
                # The page shows a request as running until its turn_finished: always write one.
                with contextlib.suppress(Exception):
                    self.studio.picker.finish(pid, "failed")
                try:
                    why = f"{failure.__class__.__name__}: {failure}" if failure else "it was interrupted"
                    self.studio.log(pid).append(
                        "turn_finished", turn_id, status="failed", usage={**empty_usage(), "duration_ms": None},
                        error=f"The studio could not finish this request ({why}).", session_id=None)
                except Exception:  # noqa: BLE001 - the log itself is gone (e.g. the project was deleted)
                    log.exception("Could not record the end of turn %s", turn_id)
            if turn_id not in self.followed and failure is not None and pid not in self.studio.deleting:
                try:    # the queue goes on, as after any failed request: nothing waits for ever
                    self._clear_stopped(pid, turn_id)
                    self.studio.ships.from_agent.pop(pid, None)
                    self.start_waiting()     # this project's queue, or another's that waited for room
                except Exception:  # noqa: BLE001
                    log.exception("Could not start the queue after turn %s", turn_id)
            self.stopped_with.pop(turn_id, None)
            self.announced.discard(turn_id)
            self.followed.discard(turn_id)

    def _clear_stopped(self, pid: str, turn_id: str) -> None:
        """A Stop clears what was waiting when it was pressed, never what was sent after it."""
        waiting = self.stopped_with.get(turn_id)
        for item in list(self.queue.get(pid, [])):
            if waiting is not None and item["queued_id"] in waiting:
                self.unqueue(pid, item["queued_id"], reason="stopped")

    async def _turn(self, pid: str, turn_id: str, text: str, selection: dict | None,
                    connection: dict, model: str | None, attachments: list[str],
                    options: dict | None = None) -> None:
        studio = self.studio
        events, workspace = studio.log(pid), studio.store.workspace(pid)
        project = studio.store.get(pid)
        started, started_at = time.monotonic(), now_iso()
        status, error, usage = "completed", None, empty_usage()
        session = {"id": project.get("session_id"), "compacted": False}
        request = None
        facts_digest, facts_short = None, False

        def emit(event: dict) -> None:
            fields = dict(event)
            kind = fields.pop("type")
            if kind == "session":  # internal: lets a harness report its session before it finishes
                session["id"] = fields.get("session_id") or session["id"]
                if fields.get("compacted"):     # the earlier messages, project facts included, were summarised
                    session["compacted"] = True
                if fields.get("skills") is not None:
                    studio.record_session({"skills": fields["skills"], "mcp_servers": fields.get("mcp_servers") or []})
                return
            if kind == "tool_call":
                if fields.get("name") == "Skill" and isinstance(fields.get("input"), dict):
                    studio.picker.note_used(pid, fields["input"].get("skill") or fields["input"].get("command") or "")
                fields["input"] = cap_input(fields.get("input"))
            elif kind == "tool_result":
                fields["summary"] = _clip(str(fields.get("summary") or ""), SUMMARY_CAP)
            events.append(kind, turn_id, **fields)

        try:
            changed = await asyncio.to_thread(ws.user_changes_since_agent, workspace)
            if not project.get("attach"):    # an attached app's ignore file is the person's own
                await asyncio.to_thread(ws.ensure_ignored, workspace)
            approve = studio.approvers[pid] = self._approver(pid, turn_id)   # studio tools ask through it too
            options = self.options[turn_id] = effort.clean(options)
            prepared = await studio.prepare_turn(pid, turn_id, text, connection,   # this request's skills and connectors
                                                 depth=options["depth"],
                                                 check_only=bool(options.get("check_only")))
            # The standing facts go in full only when this conversation has not had them as they are now.
            standing, current = studio.project_facts(pid, prepared["picked"], self.whom(pid, turn_id))
            facts_digest = hashlib.sha256(standing.encode("utf-8")).hexdigest()[:16]
            sent = project.get("facts_sent") or {}
            already = bool(project.get("session_id")) and sent == {"session_id": project.get("session_id"),
                                                                     "digest": facts_digest}
            facts_short = already

            def composed(full: bool) -> str:
                facts = "\n".join([studio.FACTS_HEAD, standing if full else studio.FACTS_SAME, current])
                return compose_prompt(text, selection, changed, workspace, attachments, facts, options)
            request = TurnRequest(
                project_id=pid, turn_id=turn_id, workspace=workspace,
                prompt=composed(not already), fresh_prompt=composed(True) if already else None,
                context=studio.system_context(),
                session_id=project.get("session_id"), connection=connection, model=model,
                text=text, selection=selection, attachments=attachments,
                approve=approve, studio_tool=lambda name, args: tools.call(studio, pid, name, args, turn_id=turn_id),
                plan_due=lambda: self.plan_due(turn_id),
                reach=studio.reach(pid),
                # A shared studio refuses what an agent may not reach for everyone but its owner.
                guest=bool(studio.settings.shared) and turn_id not in self.by_owner,
                options=options, **prepared["request"])
            if turn_id not in self.cancellable:  # Stop arrived before the harness started
                raise asyncio.CancelledError
            inner = asyncio.create_task(studio.registry.harness(connection["kind"]).run(request, emit))
            self.harness_tasks[turn_id] = inner
            result = await inner
            status = "failed" if result.status == "failed" else "completed"
            error = result.error if status == "failed" else None
            usage = {**usage, **(result.usage or {})}
            session["id"] = result.session_id or session["id"]
        except asyncio.CancelledError:
            status = "stopped"
        except Exception as exc:  # a harness crash is a failed turn, never a dead task
            log.exception("Turn %s failed", turn_id)
            status, error = "failed", str(exc) or exc.__class__.__name__
        studio.approvers.pop(pid, None)

        def halted() -> bool:   # Stop pressed, also after the agent's part had ended (stop())
            return status == "stopped" or turn_id in self.late_stop

        reported, still_wrong = turn_id in self.verified, 0
        if reported and not halted():     # the studio checks the agent's claims itself (never sends it back)
            try:
                still_wrong = await self._recheck(pid, turn_id, workspace)
            except Exception:  # noqa: BLE001 - a failed re-check only loses the extra line
                log.exception("The re-check after turn %s failed", turn_id)
        self.checked_pages.pop(turn_id, None)
        self.checked_files.pop(turn_id, None)
        if status == "completed" and (options or {}).get("verify") and not reported:
            events.append("notice", turn_id, level="warning", message=effort.NOT_REPORTED)   # never a silent pass
        self.verified.discard(turn_id)
        report, proposed = self.reports.pop(turn_id, {}), self.proposed.pop(turn_id, [])
        self.cancellable.discard(turn_id)  # from here on the turn only records its outcome
        self.harness_tasks.pop(turn_id, None)
        self._close_approvals(pid, turn_id)
        self._close_questions(pid, turn_id)

        changed_files, unsaved = False, False
        try:
            changed_files = await self._checkpoint(pid, turn_id, text, project.get("head"))
        except Exception as exc:
            unsaved = True
            log.exception("Checkpoint after turn %s failed", turn_id)
            events.append("notice", turn_id, level="error", message=f"Could not save a version: {exc}")
        try:  # the project's own back end picks up what the agent changed
            await studio.sync_app(pid, restart=changed_files)
        except Exception:
            log.exception("Could not restart the app of %s", pid)
        page_errors = 0
        if status == "completed" and changed_files and not halted():
            try:    # the studio opens the page once itself: a page that is broken when it loads is said, not found later
                page_errors = await self._look_after(pid, turn_id, workspace)
            except Exception:  # noqa: BLE001 - the look is an extra; the request still ends properly
                log.exception("The look at the page after turn %s failed", turn_id)
        if status == "completed" and not halted():    # chips under the answer; a tap only fills the chat box (nextsteps.py)
            try:
                steps = nextsteps.compose(
                    {"changed": changed_files, "verify": bool((options or {}).get("verify")), "reported": reported,
                     "page_errors": page_errors, "polish": bool((options or {}).get("polish")),
                     "can_look": self._can_look(),
                     "has_page": (workspace / "index.html").is_file() or (workspace / "studio.json").is_file(),
                     "failed": report.get("failed", 0), "still_wrong": still_wrong}, proposed)
                if steps:
                    events.append("next_steps", turn_id, steps=steps)
            except Exception:  # noqa: BLE001 - suggestions are an extra; the request still ends properly
                log.exception("Could not suggest next steps after turn %s", turn_id)
        if status == "completed" and turn_id in self.late_stop:
            # Truthful about both: the person stopped it, and the agent's work had already ended.
            # A failed request stays failed: its error is what the person needs to see.
            status = "stopped"
            kept_as = ("what it changed is saved as a version" if changed_files
                       else "what it changed could not be saved as a version (see above)" if unsaved
                       else "it had changed no files")
            events.append("notice", turn_id, level="info",
                          message=f"Stopped after the agent had already finished its part: {kept_as}; "
                                  "nothing that would have followed was started.")
        studio.picker.finish(pid, status)
        if usage.get("duration_ms") is None:
            usage["duration_ms"] = int((time.monotonic() - started) * 1000)
        if status == "failed" and not error:
            error = "The turn failed without an error message."
        # What the turn used, by model: its part of the conversation's running totals, or, for a turn
        # that ended without a result, what its messages carried (CONTRACT.md, "What a turn used, by model").
        totals, heard = usage.pop("session_models", None), usage.pop("models_heard", None)
        if heard is None and request is not None and callable(request.progress.get("heard")):
            heard = request.progress["heard"]()
        used, usage_mark = turn_models(totals, heard, session["id"], project.get("session_usage"))
        small = take_auxiliary(turn_id)      # the studio's own picking call before the turn
        used = add_counts(used, small["models"])
        if used:
            summed = sum_counts(used)
            usage["models"] = used
            usage["tokens"] = {**summed, "cache_write_1h": (usage.get("tokens") or {}).get("cache_write_1h")}
            usage["input_tokens"] = summed["input"] + summed["cache_read"] + summed["cache_write"]
            usage["output_tokens"] = summed["output"]
            if not totals:
                usage["tokens_partial"] = True
        kept = {}
        total = usage.get("cost_usd")
        if isinstance(total, (int, float)) and connection["kind"] not in SELF_PRICED:
            # The agent program's figure is the conversation's running total: keep this turn's part.
            usage["cost_usd"] = per_turn(float(total), session["id"], project.get("session_cost"))
            usage["session_cost_usd"] = total
            # Tokens times a price list: the plan's equivalent, or a bill the agent program worked out.
            usage["cost_basis"] = ("plan" if usage.get("cost_estimated")
                                   else "calculated" if connection["kind"] in AGENT_PRICED else None)
            kept = {"session_cost": {"session_id": session["id"], "total_usd": total}}
            if small["cost_usd"]:       # the picking call is a request of this turn, on its own process
                usage["cost_usd"] = round(usage["cost_usd"] + small["cost_usd"], 6)
        elif isinstance(usage.get("session_cost_usd"), (int, float)) and connection["kind"] in SELF_PRICED:
            # A gateway prices this turn itself, but the conversation's total ran on: keep it as the mark.
            kept = {"session_cost": {"session_id": session["id"], "total_usd": usage["session_cost_usd"]}}
        if usage_mark:
            kept["session_usage"] = usage_mark
        self.active.pop(pid, None)
        self.tasks.pop(pid, None)
        try:  # release the project before announcing the end, so a follow-up turn is accepted
            offer, record = {}, studio.store.get(pid)
            if status == "completed" and record.get("name") == "Untitled" and not record.get("name_offered"):
                name = suggested_name(text, workspace)  # offered once; nothing is renamed without a tap
                offer = {"name_suggestion": name, "name_offered": True} if name else {}
            if status == "completed" and session["id"] and facts_digest:
                # What this conversation now holds. Nothing after a compaction, or when the short line went
                # to a conversation other than the one that had the facts (sent in full next time).
                moved = facts_short and session["id"] != project.get("session_id")
                kept["facts_sent"] = None if session["compacted"] or moved else {"session_id": session["id"],
                                                                                  "digest": facts_digest}
            elif facts_digest:
                # A request that was stopped or failed may or may not have left its facts in the
                # conversation, and they can change back before the next one: the next message carries
                # them in full, whatever was recorded before.
                kept["facts_sent"] = None
            studio.store.update(pid, running_turn=None, session_id=session["id"], **offer, **kept)
        except ProjectNotFound:
            pass
        if connection["kind"] == GATEWAY_KIND:
            usage["cost_pending"] = True     # the gateway's own figure is read back after the turn (costs.py)
        events.append("turn_finished", turn_id, status=status, error=error, usage=usage,
                      session_id=session["id"])
        self.announced.add(turn_id)
        if usage.get("cost_pending"):
            studio.costs.settle(pid, turn_id, connection, started_at)
        if status == "stopped" and turn_id not in self.stopped_with:   # stopped by something else: all of it
            self.stopped_with[turn_id] = {item["queued_id"] for item in self.queue.get(pid, [])}
        if turn_id in self.stopped_with:
            # Stop means stop: what was queued before it and an asked-for ship do not run. A message
            # sent after the Stop is the person's next request and runs now.
            studio.ships.from_agent.pop(pid, None)
            self._clear_stopped(pid, turn_id)
        else:
            if status == "failed":
                studio.ships.from_agent.pop(pid, None)
            await studio.ships.after_turn(pid)   # "make it live" asked for during this turn
        # This project's queue, or a message another project queued while the studio was full: oldest first.
        self.start_waiting()
        # Only now has this ending dealt with the queue: marked earlier, a failure in the lines
        # above would have told _run's safety net there was nothing left for it to do.
        self.followed.add(turn_id)

    LOOK_WAIT = 8.0         # how long an app may take to come back up before the look is skipped

    def whom(self, project_id: str, turn_id: str | None) -> Whom | None:
        """Whose sign-in a look made for this turn may carry: its starter's, while it is the project's
        running turn and only its starter has steered it. Anything else (no turn, a turn that has
        ended, a turn another person answered in) is nobody."""
        if (not turn_id or self.active.get(project_id) != turn_id or turn_id not in self.started_by
                or turn_id in self.steered):
            return None
        return Whom(self.started_by[turn_id])

    def _can_look(self) -> bool:
        """Whether "Polish the look" is worth offering: a browser to look with, and a real agent.
        Replaced in tests."""
        return not self.studio.settings.fake and self.studio.looker.reason() is None

    async def _problems(self, pid: str, whom: Whom | None = None) -> dict | None:
        """Open the project's page once in the studio's own browser → {errors, failed} (lists of
        short strings), or None when it cannot be looked at (no browser, the scripted agent, an app
        that is not up). Replaced in tests."""
        studio = self.studio
        if studio.settings.fake or studio.looker.reason() is not None:
            return None
        project = studio.store.get(pid)
        if (studio.store.workspace(pid) / "studio.json").is_file():
            deadline = time.monotonic() + self.LOOK_WAIT
            while studio.app(pid).state != "running":
                if time.monotonic() > deadline:
                    return None
                await asyncio.sleep(0.4)
        seen = await studio.looker.look(f"http://127.0.0.1:{project['port']}/", studio.store.dir(pid) / "looks",
                                        width=1280, height=800, full_page=False, wait_ms=1500,
                                        tiles=False, layout=False, whom=whom)
        errors = [item["text"] for item in seen.get("console") or [] if item.get("level") in ("error", "exception")]
        failed = [f"{item.get('url')} ({item.get('status') or item.get('error') or 'failed'})"
                  for item in seen.get("failed_requests") or []]
        return {"errors": errors, "failed": failed}

    async def _look_after(self, pid: str, turn_id: str, workspace: Path) -> int:
        """After a request that changed the project: the page's own errors, as one notice. → how many."""
        if not ((workspace / "index.html").is_file() or (workspace / "studio.json").is_file()):
            return 0
        found = await self._problems(pid, whom=self.whom(pid, turn_id))
        if not found:
            return 0
        lines = [effort._cut(text, 160) for text in dict.fromkeys([*found["errors"], *found["failed"]])]
        if not lines:
            return 0
        shown = "; ".join(lines[:3]) + (f"; and {len(lines) - 3} more" if len(lines) > 3 else "")
        self.studio.log(pid).append(
            "notice", turn_id, level="warning",
            message=f"The studio opened the page after this request and it shows {len(lines)} "
                    f"error{'s' if len(lines) != 1 else ''} when it loads: {shown}")
        return len(lines)

    async def _checkpoint(self, pid: str, turn_id: str, text: str, head_before: str | None) -> bool:
        """One `agent` checkpoint when the turn changed files (also when the agent committed itself)."""
        studio, workspace = self.studio, self.studio.store.workspace(pid)
        message = " ".join(text.split())
        message = message[:70] + ("…" if len(message) > 70 else "")
        if await studio.checkpoint(pid, "agent", message, turn_id):
            return True
        head = await asyncio.to_thread(ws.head, workspace)
        if head and head_before and head != head_before:
            described = await asyncio.to_thread(ws.describe, workspace, head, head_before)
            studio.record_checkpoint(pid, {**described, "kind": "agent"}, turn_id)
            return True
        return False
