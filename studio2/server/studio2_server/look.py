"""The agent's eyes: load a project page in a headless browser, return a screenshot and what
the browser complained about (CONTRACT.md, "Look").

Uses a Chromium that is already in the Playwright cache on this machine. It never downloads
one: without a cached browser (or without the optional `playwright` package) the tool reports
itself unavailable and the studio simply does not offer it to the agent.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import logging
import os
import re
import sys
import time
from pathlib import Path

from . import layout as measure

log = logging.getLogger(__name__)

MAX_HEIGHT, KEEP = 6_000, 12
NARROW = 700                    # below this a look is a phone's: twice the pixel density, shorter pieces
TILE, TILE_NARROW = 1_300, 1_100   # a piece's height in page pixels: what a model still reads at full size
TEXT_CAP, LIST_CAP = 300, 30
DIALOG_ANSWERS = ("dismiss", "accept")
RECHECK = 5.0       # seconds before a "cannot look" is checked again; a busy turn asks often
PLAYWRIGHT_PIN = "playwright==1.62.0"   # the `look` extra in pyproject.toml


def browser_folders() -> list[Path]:
    """Where a cached Chromium is looked for, in order; the first that exists is searched."""
    return [Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or Path.home() / "Library/Caches/ms-playwright"),
            Path.home() / ".cache/ms-playwright"]


def find_browser() -> Path | None:
    first, second = browser_folders()
    root = first if first.is_dir() else second
    found: list[tuple[int, int, Path]] = []
    for entry in root.glob("chromium*-*") if root.is_dir() else []:
        match = re.fullmatch(r"(chromium_headless_shell|chromium)-(\d+)", entry.name)
        if not match:
            continue
        names = ("chrome-headless-shell", "headless_shell") if match.group(1) != "chromium" else (
            "Chromium", "chrome")
        for exe in entry.rglob("*"):
            if exe.name in names and exe.is_file() and os.access(exe, os.X_OK):
                found.append((int(match.group(2)), 1 if match.group(1) != "chromium" else 0, exe))
                break
    return max(found)[2] if found else None


def why_not() -> str | None:
    """None when the package imports and a cached Chromium is there; otherwise what is missing and how to get it."""
    from .config import STUDIO2_ROOT

    # A package installed after the studio started is in a folder whose listing Python may have
    # cached; forget those listings so the import below sees it.
    importlib.invalidate_caches()
    try:
        import playwright.async_api  # noqa: F401
    except ImportError:
        return (f"The optional `look` extra ({PLAYWRIGHT_PIN}) is not installed in the studio's environment. "
                f"Install it with `cd {STUDIO2_ROOT} && uv pip install -e '.[look]'`; the studio checks again "
                "within a few seconds, and if it still says this, restart the studio (`studio stop`, then "
                "`studio start`). It also needs a cached Chromium; it never downloads one.")
    if find_browser() is None:
        first, second = browser_folders()
        where = str(first) if first.is_dir() else f"{first}, which does not exist, then {second}"
        return (f"No Chromium is cached on this machine (looked in {where}), and the studio never downloads "
                f"one. To get one, run `{sys.executable} -m playwright install chromium` yourself (about 170 MB), "
                "or set PLAYWRIGHT_BROWSERS_PATH to a folder that already holds a Playwright Chromium and "
                "restart the studio.")
    return None


class LookUnavailable(Exception):
    pass


class Looker:
    def __init__(self, sessions=None):
        self.sessions = sessions        # session.Sessions: what a context for a project page starts with
        self._playwright = self._browser = None
        self._lock = asyncio.Lock()
        self._slots = asyncio.Semaphore(2)
        self._reason: str | None = None
        self._checked: float | None = None     # when it was last checked (monotonic seconds)

    def reason(self) -> str | None:
        """None when the tool can work; otherwise why not, with what to do about it.

        A "can work" is kept. A "cannot" is checked again after RECHECK seconds, so a package or
        browser installed while the studio runs is found without a restart."""
        now = time.monotonic()
        if self._checked is not None and (self._reason is None or now - self._checked < RECHECK):
            return self._reason
        self._checked, self._reason = now, why_not()
        return self._reason

    async def _ensure(self):
        if self.reason():
            raise LookUnavailable(self._reason)
        async with self._lock:
            if self._browser is None or not self._browser.is_connected():
                from playwright.async_api import async_playwright
                self._playwright = self._playwright or await async_playwright().start()
                # On a Mac, draw WebGL with the real graphics chip: the software renderer shows a 3D
                # page correctly but at a few frames a second, which matters when rendering video.
                args = ["--use-angle=metal"] if sys.platform == "darwin" else []
                try:
                    self._browser = await self._playwright.chromium.launch(executable_path=str(find_browser()), args=args)
                except Exception:
                    if not args:
                        raise
                    self._browser = await self._playwright.chromium.launch(executable_path=str(find_browser()))
        return self._browser

    async def browser(self):
        """The shared headless browser, started on first use (media.py renders with it too)."""
        return await self._ensure()

    def slot(self):
        """`async with looker.slot():` — at most two pages are open in the browser at once."""
        return self._slots

    async def _open(self, browser, url: str | None, whom=None, **options):
        """→ (context, plan). Every context the studio opens comes from here: for a project's own
        page it carries the sign-in of the person `whom` stands for (session.Whom; None: nobody's)
        or the agent's kept one (session.py); for any other URL, or `url` None, nothing."""
        if self.sessions is None:
            return await browser.new_context(**options), None
        return await self.sessions.open(browser, url, whom, **options)

    async def new_context(self, url: str | None, whom=None, **options):
        """A browser context for loading `url` (media.py renders with it), signed in at most as `whom`."""
        context, _plan = await self._open(await self._ensure(), url, whom, **options)
        return context

    async def look(self, url: str, directory: Path, *, width: int = 1440, height: int = 900,
                   dark: bool = False, full_page: bool = True, wait_ms: int = 1200,
                   actions: list[dict] | None = None, tiles: bool = True, layout: bool = True,
                   top: int = 0, signed_in: bool = True, dialogs: str = "dismiss", whom=None) -> dict:
        """Load `url`, act, and save a picture of it. `tiles`: also save the page as pieces a model
        can read (the one picture of a tall page reaches it scaled down). `layout`: also measure
        the page (layout.py). The studio's own looks ask for neither. `top`: where the picture
        starts, in page pixels, for the parts of a long page below the first MAX_HEIGHT.
        `signed_in` False: a clean browser, for a picture that leaves the project. `whom`: the person
        (session.Whom) whose sign-in the look may carry; None, nobody's. `dialogs`: "dismiss"
        (Cancel, as a browser with no one there would) or "accept" (OK; a prompt gets its default text)
        for every alert, confirm, prompt or beforeunload during this look; each is listed in `dialogs`."""
        if dialogs not in DIALOG_ANSWERS:
            raise ValueError('dialogs is "dismiss" or "accept".')
        browser = await self._ensure()
        directory.mkdir(parents=True, exist_ok=True)
        console: list[dict] = []
        failed: list[dict] = []
        seen_dialogs: list[dict] = []

        async def answer(dialog) -> None:
            # Once a handler is set Playwright no longer answers by itself: every dialog must be
            # answered here, or the page waits on it until the look times out.
            item = {"type": dialog.type, "message": dialog.message[:TEXT_CAP],
                    "answer": "accepted" if dialogs == "accept" else "dismissed"}
            try:
                if dialogs == "accept":
                    if dialog.type == "prompt":
                        item["text"] = dialog.default_value[:TEXT_CAP]
                        await dialog.accept(dialog.default_value)
                    else:
                        await dialog.accept()
                else:
                    await dialog.dismiss()
            except Exception as exc:  # noqa: BLE001 - the page closed or moved on; say so, never stall the look
                item["answer"] = "unanswered"
                item["error"] = " ".join(str(exc).split())[:TEXT_CAP]
            if len(seen_dialogs) < LIST_CAP:
                seen_dialogs.append(item)
        async with self._slots:
            # A phone's screen has at least twice the pixels of its CSS width; the pieces use them.
            density = 2 if tiles and width < NARROW else 1
            context, plan = await self._open(browser, url if signed_in else None, whom if signed_in else None,
                                             viewport={"width": width, "height": height},
                                             device_scale_factor=density,
                                             color_scheme="dark" if dark else "light")
            try:
                page = await context.new_page()
                page.on("console", lambda m: console.append({"level": m.type, "text": m.text[:TEXT_CAP]})
                        if m.type in ("error", "warning") else None)
                page.on("dialog", answer)
                page.on("pageerror", lambda e: console.append({"level": "exception", "text": str(e)[:TEXT_CAP]}))
                page.on("requestfailed", lambda r: failed.append(
                    {"url": r.url[:TEXT_CAP], "status": None, "error": (r.failure or "")[:120]}))
                page.on("response", lambda r: failed.append(
                    {"url": r.url[:TEXT_CAP], "status": r.status, "error": None})
                        if r.status >= 400 and not r.url.endswith("/favicon.ico") else None)
                status = None
                try:
                    response = await page.goto(url, wait_until="load", timeout=20_000)
                    status = response.status if response else None
                    with contextlib.suppress(Exception):
                        await page.wait_for_load_state("networkidle", timeout=6_000)
                except Exception as exc:
                    console.append({"level": "exception", "text": f"The page did not finish loading: {exc}"[:TEXT_CAP]})
                done = []
                for index, action in enumerate((actions or [])[:30]):
                    try:
                        await self._act(page, action)
                        done.append({"index": index, "ok": True, "error": None})
                    except Exception as exc:
                        done.append({"index": index, "ok": False, "error": " ".join(str(exc).split())[:TEXT_CAP]})
                await page.wait_for_timeout(max(0, min(wait_ms, 10_000)))
                size = await page.evaluate(
                    "() => ({w: document.documentElement.scrollWidth, h: document.documentElement.scrollHeight})")
                top = max(0, min(int(top or 0), max(0, size["h"] - 200))) if full_page else 0
                shot_height = min(max(size["h"] - top, 200 if top else height), MAX_HEIGHT) if full_page else height
                # JPEG: a tall page as PNG runs to several megabytes, which the agent then has to carry.
                stamp = int(time.time() * 1000)
                target = directory / f"look-{stamp}.jpg"
                # scale="css": one image pixel per page pixel whatever the density, as before.
                await page.screenshot(path=str(target), type="jpeg", quality=82, scale="css",
                                      clip={"x": 0, "y": top, "width": width, "height": shot_height}, full_page=full_page)
                pieces = []
                cuts = measure.tiles(shot_height, TILE_NARROW if width < NARROW else TILE) if tiles else []
                if len(cuts) > 1 or (cuts and density > 1):
                    for number, (start, tall) in enumerate(cuts, 1):
                        piece = directory / f"look-{stamp}-{number}.jpg"
                        await page.screenshot(path=str(piece), type="jpeg", quality=80, full_page=full_page,
                                              clip={"x": 0, "y": top + start, "width": width, "height": tall})
                        pieces.append({"image": str(piece), "top": top + start, "height": tall})
                title = await page.title()
                text = (await page.evaluate("() => document.body ? document.body.innerText : ''"))[:1500]
                measured = None
                if layout:     # last: it may scroll the page
                    try:
                        measured = measure.report(await page.evaluate(
                            measure.AUDIT_JS, {"per": measure.PER_KIND, "max": measure.MAX_ELEMENTS}))
                    except Exception:  # noqa: BLE001 - the measurements are an extra; the look still succeeds
                        log.debug("could not measure the layout of %s", url, exc_info=True)
                if plan is not None:
                    await self.sessions.keep(plan, context, page)
            finally:
                await context.close()
        self._prune(directory)
        extra = {"tiles": pieces} if tiles else {}
        if plan is not None:
            extra.update(plan.fields())
        if layout:
            extra["layout"] = measured
        return {"image": str(target), "url": url, "status": status, "title": title,
                "viewport": {"width": width, "height": height}, "dark": dark,
                "page_height": size["h"], "captured_from": top, "captured_height": shot_height,
                "cut_off": bool(full_page and size["h"] > top + shot_height),
                "wider_than_viewport": size["w"] > width + 1,
                "actions": done, "dialogs": seen_dialogs, "console": console[:LIST_CAP], "failed_requests": failed[:LIST_CAP],
                "text_start": text, **extra}

    @staticmethod
    def _prune(directory: Path) -> None:
        """Keep the last KEEP looks, each with its pieces (look-<ms>.jpg, look-<ms>-<n>.jpg)."""
        stamps = sorted({name.stem.split("-")[1] for name in directory.glob("look-*.*")})
        for stamp in stamps[:-KEEP]:
            for old in [*directory.glob(f"look-{stamp}.*"), *directory.glob(f"look-{stamp}-*.*")]:
                old.unlink(missing_ok=True)

    async def drawing_shots(self, url: str, drawing: dict, directory: Path, stem: str, whom=None) -> list[dict]:
        """Redraw the person's marks on a fresh render → [{file, marks}] one image per marked region,
        signed in at most as `whom` (the person who drew)."""
        from .drawing import REPLAY_JS, regions
        browser = await self._ensure()
        directory.mkdir(parents=True, exist_ok=True)
        width, height = drawing["viewport"]["width"], drawing["viewport"]["height"]
        async with self._slots:
            context, _plan = await self._open(
                browser, url, whom, viewport={"width": width, "height": height}, device_scale_factor=2 if width < 700 else 1,
                color_scheme="dark" if drawing.get("dark") else "light")
            try:
                page = await context.new_page()
                await page.goto(url, wait_until="load", timeout=20_000)
                with contextlib.suppress(Exception):
                    await page.wait_for_load_state("networkidle", timeout=6_000)
                await page.wait_for_timeout(800)
                placed = await page.evaluate(REPLAY_JS, drawing)
                shots = []
                for index, region in enumerate(regions(placed["boxes"], width, placed["page"]["height"]), 1):
                    target = directory / f"{stem}-{index}.jpg"
                    await page.screenshot(path=str(target), type="jpeg", quality=80, full_page=True, clip=region["clip"])
                    shots.append({"file": target, "marks": region["marks"]})
                return shots
            finally:
                await context.close()

    async def rendered(self, url: str) -> tuple[str, str]:
        """→ (final URL, HTML after scripts ran) for a page that builds itself in the browser."""
        browser = await self._ensure()
        async with self._slots:
            # An outside page: never anything of a project's sign-in (url None), whatever its address.
            context, _plan = await self._open(browser, None, viewport={"width": 1366, "height": 900})
            try:
                page = await context.new_page()
                await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
                with contextlib.suppress(Exception):
                    await page.wait_for_load_state("networkidle", timeout=8_000)
                return page.url, await page.content()
            finally:
                await context.close()

    @staticmethod
    async def _act(page, action: dict) -> None:
        timeout = 5_000
        if "fill" in action:
            await page.fill(str(action["fill"]), str(action.get("value", "")), timeout=timeout)
        elif "click" in action:
            await page.click(str(action["click"]), timeout=timeout)
        elif "hover" in action:
            await page.hover(str(action["hover"]), timeout=timeout)
        elif "press" in action:
            await page.keyboard.press(str(action["press"]))
        elif "select" in action:
            await page.select_option(str(action["select"]), str(action.get("value", "")), timeout=timeout)
        elif "wait_for" in action:
            await page.wait_for_selector(str(action["wait_for"]), timeout=10_000)
        elif "wait_ms" in action:
            await page.wait_for_timeout(max(0, min(int(action["wait_ms"]), 10_000)))
        else:
            raise ValueError("Unknown action. Use fill, click, hover, press, select, wait_for or wait_ms.")

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            if self._browser:
                await self._browser.close()
        with contextlib.suppress(Exception):
            if self._playwright:
                await self._playwright.stop()
        self._browser = self._playwright = None
