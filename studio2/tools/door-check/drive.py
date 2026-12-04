"""The real-browser run: a person behind the gate opens a project; its page has its own address.

    python drive.py <proxy port> <data folder> <where pictures go>
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROXY, DATA, OUT = f"http://127.0.0.1:{sys.argv[1]}", Path(sys.argv[2]), Path(sys.argv[3])
STUDIO = "https://studio.app.test"
PASS = "__Host-studio2_page"
PAGE_HTML = """<!doctype html><html><head><meta charset="utf-8"><title>Report</title>
<link rel="stylesheet" href="style.css"></head><body>
<h1 id="report">QUARTERLY REPORT</h1><img id="pic" src="dot.svg" width="20" height="20">
<p id="data">loading</p><p id="cookies"></p>
<script>
fetch('data.json').then(r => r.json()).then(d => { document.getElementById('data').textContent = 'data: ' + d.rows; })
  .catch(e => { document.getElementById('data').textContent = 'FETCH FAILED ' + e; });
document.getElementById('cookies').textContent = 'script sees: [' + document.cookie + ']';
</script></body></html>"""
failures: list[str] = []


def check(what: str, ok: bool, detail: str = "") -> None:
    print(("  ok    " if ok else "  FAIL  ") + what + (f"   ({detail})" if detail and not ok else ""), flush=True)
    if not ok:
        failures.append(what)


def page_frame(page, name: str, text: str = "QUARTERLY REPORT", wait: int = 15000):
    """The frame showing the project's page, once it holds the report."""
    deadline = wait
    while deadline > 0:
        for frame in page.frames:
            if name in frame.url:
                try:
                    if text in (frame.text_content("body", timeout=500) or ""):
                        return frame
                except Exception:
                    pass
        page.wait_for_timeout(250)
        deadline -= 250
    return None


def run(kind: str, width: int, height: int) -> None:
    print(f"\n== {kind} at {width}x{height} ==", flush=True)
    with sync_playwright() as p:
        browser = getattr(p, kind).launch(proxy={"server": PROXY})
        try:
            device = browser.new_context(viewport={"width": width, "height": height}, ignore_https_errors=True)
            page = device.new_page()

            # Not signed in anywhere: the studio shows the gate, and so does a page's address, at the studio's name.
            page.goto(STUDIO + "/")
            check("not signed in: the studio's address shows the gate", page.locator("#gate").count() == 1)

            # One sign-in, at the studio's address.
            page.goto(STUDIO + "/__gate/sign-in?email=guest@example.com")
            page.wait_for_selector("#root", state="attached")
            made = page.evaluate("""async () => (await fetch('/api/projects', {method: 'POST',
                headers: {'Content-Type': 'application/json'}, body: JSON.stringify({name: 'Report'})})).json()""")
            name = f"p{made['port']}-studio.app.test"
            check("the project's page has its own address", made["preview_url"] == f"https://{name}/", made["preview_url"])
            folder = DATA / "projects" / made["id"] / "workspace"
            (folder / "index.html").write_text(PAGE_HTML)
            (folder / "style.css").write_text("h1{color:#0a7}")
            (folder / "dot.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><circle cx="10" cy="10" r="9" fill="#0a7"/></svg>')
            (folder / "data.json").write_text(json.dumps({"rows": 42}))

            # Open the project as a person does. Watch every place the tab itself goes, and every answer.
            tab_went, answers = [], []
            page.on("framenavigated", lambda frame: tab_went.append(frame.url) if frame == page.main_frame else None)
            page.on("response", lambda response: answers.append((response.status, response.url.split("ticket=")[0])))
            page.goto(f"{STUDIO}/p/{made['id']}")
            frame = page_frame(page, name)
            check("the page shows in the studio's frame, first time, with no screen", frame is not None,
                  "; ".join(f.url for f in page.frames))
            if frame is None:
                page.screenshot(path=str(OUT / f"{kind}-{width}-failed.png"))
                return
            frame.wait_for_function("document.getElementById('data').textContent !== 'loading'")
            check("what the page fetches arrives too", frame.text_content("#data") == "data: 42", frame.text_content("#data") or "")
            check("its picture and style arrive too", frame.evaluate(
                "document.getElementById('pic').naturalWidth > 0 && getComputedStyle(document.getElementById('report')).color !== 'rgb(0, 0, 0)'"))
            check("the tab never left the studio", all(url.startswith(STUDIO + "/") for url in tab_went), str(tab_went))
            check("the gate's screen was never shown", page.locator("#gate").count() == 0)
            chain = [status for status, url in answers if "/page-pass" in url or "/__studio/enter" in url or url == f"https://{name}/"]
            check("the way in was three redirects and the page", chain[:4] == [302, 302, 302, 200], str(chain))
            passes = [c for c in device.cookies() if c["name"] == PASS and c["domain"] == name]
            check("one pass, for the page's address only, secure, that scripts cannot read",
                  len(passes) == 1 and passes[0]["httpOnly"] and passes[0]["secure"] and passes[0]["sameSite"] == "Lax"
                  and not [c for c in device.cookies() if c["name"] in (PASS, "studio2_page") and c["domain"] != name
                           and not c["domain"].endswith("-studio.app.test")],
                  str(device.cookies()))
            check("the page's own script does not see the pass", "studio2_" not in (frame.text_content("#cookies") or ""))
            page.screenshot(path=str(OUT / f"{kind}-{width}-in-the-studio.png"))

            # Again: the pass is kept, so nothing is asked of the studio.
            answers.clear()
            page.reload()
            check("opened again, the page loads straight away", page_frame(page, name) is not None
                  and not any("/page-pass" in url for _status, url in answers), str([a for a in answers if "pass" in a[1]]))

            # The page's address by itself, in a tab of its own.
            alone = device.new_page()
            alone.goto(f"https://{name}/")
            check("the page's own address opens in a tab of its own", "QUARTERLY REPORT" in (alone.text_content("body") or ""))
            alone.close()

            # A pass an app spoiled, or one from before the key changed: the next load mends it by itself.
            device.clear_cookies(name=PASS)
            device.add_cookies([{"name": PASS, "value": "spoiled.0000", "url": f"https://{name}/", "secure": True, "httpOnly": True}])
            page.reload()
            check("a spoiled pass mends itself", page_frame(page, name) is not None)
            # A link to the way in that this person made, opened by somebody else: it must do nothing there.
            made_link = device.request.get(f"{STUDIO}/page-pass?to=https%3A%2F%2F{name}%2F&state={'ab' * 32}", max_redirects=0,
                                           headers={"Sec-Fetch-Dest": "document"})
            link = made_link.headers.get("location", "")
            check("a signed-in person can get a link to the way in (what the next check tries to misuse)",
                  made_link.status == 302 and "/__studio/enter?ticket=" in link, f"{made_link.status} {link[:60]}")
            device.close()

            victim = browser.new_context(viewport={"width": width, "height": height}, ignore_https_errors=True)
            theirs = victim.new_page()
            theirs.goto(STUDIO + "/__gate/sign-in?email=owner@example.com")
            if link:
                theirs.goto(link)
            check("someone else's link to the way in does nothing in another browser",
                  "did not finish here" in (theirs.text_content("body") or "")
                  and not [c for c in victim.cookies() if c["name"] == PASS], theirs.url.split("ticket=")[0])
            victim.close()

            # Another device, signed in nowhere: the only screen is the gate's, at the studio's address.
            other = browser.new_context(viewport={"width": width, "height": height}, ignore_https_errors=True)
            visitor = other.new_page()
            print("  -- another device --", flush=True)
            visitor.goto(f"https://{name}/")
            check("another device, not signed in: the page's address leads to the gate at the studio's address",
                  visitor.url.startswith(STUDIO + "/page-pass") and visitor.locator("#gate").count() == 1,
                  visitor.url + " :: " + (visitor.content() or "")[:300])
            check("and it holds no pass", not [c for c in other.cookies() if c["name"] == PASS])
            straight = visitor.evaluate("""async (url) => { try { return (await fetch(url, {mode: 'no-cors', credentials: 'include'})).type } catch (e) { return 'failed' } }""", f"https://{name}/data.json")
            check("and the page's files are refused to it", "401 GET " + name + "/data.json" in open(sys.argv[4]).read(), straight)
            # It signs in once at the studio, and the same address then opens.
            visitor.goto(STUDIO + "/__gate/sign-in?email=owner@example.com")
            visitor.goto(f"https://{name}/")
            check("after one sign-in at the studio, the page opens there too", "QUARTERLY REPORT" in (visitor.text_content("body") or ""))
            other.close()
        finally:
            browser.close()


for kind, width, height in (("chromium", 1440, 900), ("chromium", 820, 1180), ("chromium", 390, 844)):
    try:
        run(kind, width, height)
    except Exception as exc:        # a browser that is not installed here is said, not hidden
        check(f"{kind} at {width} ran", False, repr(exc)[:400])
print("\nFAILED: " + "; ".join(failures) if failures else "\nALL PASSED", flush=True)
sys.exit(1 if failures else 0)
