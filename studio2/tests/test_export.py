"""Export (CONTRACT.md): one HTML file with its styles, scripts, pictures and data inside, a folder
to host or run, what each leaves out or still needs, and the cases that are refused with a reason."""

import base64
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pytest

from studio2_server import export

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Sales</title>
<link rel="stylesheet" href="css/app.css">
<link rel="icon" href="img/dot.png">
<link rel="stylesheet" href="https://fonts.example.org/font.css">
<script src="https://cdn.example.com/chart.js"></script>
</head><body>
<h1>Sales</h1><img src="img/dot.png" alt=""><img src="https://img.example.net/logo.png" alt="">
<a href="about.html">About</a><a href="https://example.org/x.html">Elsewhere</a>
<script src="app.js"></script>
</body></html>
"""


def make(workspace, files):
    for path, content in files.items():
        target = workspace / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content) if isinstance(content, bytes) else target.write_text(content, "utf-8")


def folder(workspace, project):
    target = workspace.parent / "export-test.zip"
    export.folder_zip(workspace, project, target)
    return zipfile.ZipFile(io.BytesIO(target.read_bytes()))


@pytest.fixture
def site(studio, project):
    workspace = studio.store.workspace(project["id"])
    make(workspace, {
        "index.html": PAGE, "about.html": "<h1>About</h1>",
        "css/app.css": '@import "base.css";\nbody { background: url("../img/dot.png"); }\n.x { background: url(https://img.example.net/bg.png); }\n',
        "css/base.css": "h1 { color: teal; }\n",
        "app.js": 'fetch("data/sales.json").then(r => r.json()).then(d => document.title = d.total);\nvar end = "</script>";\n',
        "img/dot.png": PNG, "data/sales.json": '{"total": 42}', "data/rows.csv": "a,b\n1,2\n",
        "sources/index.json": '{"sources": []}', "sources/s1.txt": "someone else's article",
        "research/notes.md": "working notes", "attachments/upload.pdf": b"%PDF", "state/app.db": b"db",
        ".env": "SECRET=1", "config/.env.local": "SECRET=2", "scripts/build.py": "print('x')\n"})
    return workspace


def test_one_file_holds_the_styles_scripts_pictures_and_data(site):
    built = export.one_file(site)
    html = built["html"]
    assert built["available"] and built["reason"] is None and built["bytes"] == len(html.encode())
    assert "h1 { color: teal; }" in html and '<link rel="stylesheet" href="css/app.css">' not in html     # the sheet and its import
    assert 'url("data:image/png;base64,' in html                                  # a picture named by the sheet
    assert '<img src="data:image/png;base64,' in html and 'rel="icon" href="data:image/png' in html
    assert 'fetch("data/sales.json")' in html and '<script src="app.js">' not in html
    assert 'var end = "<\\/script>";' in html                                     # cannot end the script early
    assert html.count("Studio export: the page's data files are inside") == 1 and html.index("Studio export") < html.index("<title>")
    assert built["inlined"] == 4 and built["embedded"]["files"] == 3              # sales.json, rows.csv, sources/index.json
    assert base64.b64encode(b'{"total": 42}').decode() in html
    # What is still outside is said.
    assert built["external"] == ["cdn.example.com", "fonts.example.org", "img.example.net"]
    assert any("about.html" in note and "1 other page" in note for note in built["notes"])
    assert "It still loads from: cdn.example.com, fonts.example.org, img.example.net." in html
    # What must never leave.
    for secret in ("someone else's article", "working notes", "SECRET", "%PDF"):
        assert secret not in html
    assert html.lstrip().lower().startswith("<!doctype html>")


def test_the_script_that_answers_requests_is_valid_javascript(tmp_path):
    if not shutil.which("node"):
        pytest.skip("node is not here")
    shim = export.SHIM.replace("__FILES__", "{}").replace("__DIR__", '""')
    source = tmp_path / "shim.js"
    source.write_text(shim[shim.index(">") + 1: shim.rindex("</script>")], "utf-8")
    done = subprocess.run(["node", "--check", str(source)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    assert "window.fetch=" in shim and "XMLHttpRequest" in shim          # both ways a page loads data


def test_a_page_in_a_folder_and_names_that_point_nowhere(site):
    make(site, {"docs/guide.html": '<link rel="stylesheet" href="../css/base.css"><img src="/img/dot.png">'
                                   '<img src="../../outside.png"><img src="gone.png"><script>var t = `${base}/x.png`;</script>'})
    built = export.one_file(site, "docs/guide.html")
    assert built["available"] and "h1 { color: teal; }" in built["html"] and built["html"].count("data:image/png") == 1
    assert '__DIR__' not in built["html"] and '"docs/"' in built["html"]          # requests are resolved from the page's folder
    assert any("gone.png" in note for note in built["notes"]) and not any("outside" in note for note in built["notes"])
    assert export.one_file(site, "nope.html")["reason"].startswith("There is no page")
    assert export.one_file(site, "data/sales.json")["available"] is False
    assert export.one_file(site, "../index.html")["available"] is False


def test_every_address_of_a_picture_is_inside_and_nothing_else_in_the_tag_changes(site):
    make(site, {"img/b.png": PNG, "img/c.png": PNG, "media/clip.mp4": b"\x00\x00\x00\x18ftypmp42", "img/sprite.svg": "<svg/>",
                "pics.html": '<img src="img/dot.png" srcset="img/dot.png 1x, img/b.png 2x" alt="img/dot.png" title=img/dot.png>'
                             '<picture><source srcset="img/c.png" media="(min-width: 10px)">'
                             '<source srcset="img/b.png 2x,https://img.example.net/w.png 3x">'
                             '<img src="img/dot.png" alt=""></picture>'
                             '<img srcset="img/gone.png 2x" alt="">'
                             '<video><source src="media/clip.mp4" type="video/mp4"></video>'
                             '<div style="background-image: url(&quot;img/b.png&quot;); color: red">x</div>'
                             "<p style='background:url(img/c.png)'>y</p>"
                             '<object data="img/c.png" type="image/png"></object>'
                             '<svg><image href="img/b.png" width="1" height="1"/>'
                             '<use href="img/sprite.svg#a"/></svg>'})
    built = export.one_file(site, "pics.html")
    html = built["html"]
    assert built["available"]
    # The only local names left: the alt text, the title, a picture that does not exist and the <use>.
    page = html.split("</script>", 1)[1]                  # after the script that holds the data files
    assert re.findall(r"img/[a-z]+\.[a-z]+", page) == ["img/dot.png", "img/dot.png", "img/gone.png", "img/sprite.svg"]
    assert "media/clip.mp4" not in html
    # Only the value of an address changes: the alt text and the title keep their words.
    assert 'alt="img/dot.png"' in html and "title=img/dot.png" in html
    # Each candidate keeps its descriptor; a picture named twice is inside both times.
    assert re.search(r'srcset="data:image/png;base64,[A-Za-z0-9+/=]+ 1x, data:image/png;base64,[A-Za-z0-9+/=]+ 2x"', html)
    assert re.search(r'<source srcset="data:image/png;base64,[A-Za-z0-9+/=]+" media="\(min-width: 10px\)">', html)
    assert re.search(r'srcset="data:image/png;base64,[A-Za-z0-9+/=]+ 2x, https://img.example.net/w.png 3x"', html)
    assert '<source src="data:video/mp4;base64,' in html and 'data="data:image/png;base64,' in html
    assert '<image href="data:image/png;base64,' in html
    assert "url(&quot;data:image/png;base64," in html and "color: red" in html and "url(&quot;data:image/png" in html
    assert "img.example.net" in built["external"]
    # What one file cannot hold, or names nothing, is said.
    assert any("img/gone.png" in note for note in built["notes"])
    assert any("img/sprite.svg" in note and "<use>" in note for note in built["notes"])


SCRIPTS = {
    "double": 'const u = "<div style=\\"background:url(img/a.png)\\"></div>";',
    "single": "const v = '<img src=\"img/dot.png\" srcset=\"img/dot.png 2x\" style=\"background:url(img/dot.png)\">';",
    "single-escaped": "const w = '<img src=\\'img/dot.png\\'><link rel=\\'icon\\' href=\\'img/dot.png\\'>';",
    "template": "const x = `<p style=\"background:url('img/a.png')\"><img src=\"img/dot.png\"></p><style>.q{background:url(img/a.png)}</style>`;",
}
JSON_BLOB = '{"card": "<img src=\\"img/a.png\\" style=\\"background:url(img/a.png)\\">"}'


def test_html_inside_a_script_or_other_text_is_never_changed(site):
    scripts = "".join(f"<script>{code}</script>" for code in SCRIPTS.values())
    make(site, {"img/a.png": PNG, "ui.js": 'document.body.insertAdjacentHTML("beforeend", "<img src=\\"img/a.png\\">");\n',
                "text.html": "<!doctype html><html><head><title>&lt;img src=\"img/dot.png\"&gt; x</title>"
                             "<style>/* <img src=\"img/dot.png\"> */ .a{background:url(img/a.png)}</style></head><body>"
                             + scripts + f'<script type="application/json" id="blob">{JSON_BLOB}</script>'
                             '<script src="ui.js"></script>'
                             '<textarea><img src="img/dot.png" style="background:url(img/dot.png)"></textarea>'
                             '<!-- <img src="img/dot.png"> --><img id="real" src="img/dot.png" alt=""></body></html>'})
    built = export.one_file(site, "text.html")
    html = built["html"]
    for code in list(SCRIPTS.values()) + [JSON_BLOB, '"<img src=\\"img/a.png\\">"']:
        assert code in html, code                                                     # every script exactly as written
    assert '<textarea><img src="img/dot.png" style="background:url(img/dot.png)"></textarea>' in html
    assert '<!-- <img src="img/dot.png"> -->' in html and '<title>&lt;img src="img/dot.png"&gt; x</title>' in html
    assert '/* <img src="img/dot.png"> */ .a{background:url("data:image/png;base64,' in html   # the style is still CSS
    assert '<img id="real" src="data:image/png;base64,' in html                       # a real tag still goes inside
    # The pictures the scripts build markup with are said, since they cannot go inside.
    assert any("script" in note and "img/a.png" in note and "img/dot.png" in note for note in built["notes"])
    assert not any("“" in note for note in built["notes"])                            # and nothing is reported missing
    if shutil.which("node"):
        for number, code in enumerate(re.findall(r"<script>(.*?)</script>", html, re.S)):
            source = site.parent / f"script-{number}.js"
            source.write_text(code, "utf-8")
            done = subprocess.run(["node", "--check", str(source)], capture_output=True, text=True)
            assert done.returncode == 0, (code, done.stderr)


def test_a_base_inside_the_project_is_where_addresses_start(site):
    make(site, {"pages/based.html": '<base href="../"><img src="img/dot.png" alt=""><script>fetch("data/sales.json")</script>',
                "elsewhere.html": '<base href="https://cdn.example.com/site/"><img src="img/dot.png" alt="">'})
    based = export.one_file(site, "pages/based.html")
    assert '<img src="data:image/png;base64,' in based["html"] and not based["notes"]
    assert 'var F=' in based["html"] and ',D=""' in based["html"]                   # requests start from the base too
    elsewhere = export.one_file(site, "elsewhere.html")
    assert any("<base href=" in note and "cdn.example.com" in note for note in elsewhere["notes"])


def test_a_srcset_is_read_the_way_a_browser_reads_it():
    assert export._srcset("a.png 1x, b.png 2x") == [("a.png", " 1x"), ("b.png", " 2x")]
    assert export._srcset("a.png, b.png 2x,c.png") == [("a.png", ""), ("b.png", " 2x"), ("c.png", "")]
    assert export._srcset("a.png,b.png 2x") == [("a.png,b.png", " 2x")]        # a comma inside an address is part of it
    assert export._srcset(" data:image/png;base64,AA== 1x , c.png 640w") == \
        [("data:image/png;base64,AA==", " 1x"), ("c.png", " 640w")]
    assert export._srcset("") == []


def test_what_one_file_cannot_hold_is_refused_with_the_reason(site, monkeypatch):
    make(site, {"mod.html": '<script type="module" src="main.js"></script>', "main.js": 'import { x } from "./lib.js";\n',
                "lib.js": "export const x = 1;\n",
                "inline.html": '<script type="importmap">{"imports": {"three": "https://cdn.example.com/three.js"}}</script>'
                               '<script type="module">import * as T from "three"; import "./lib.js";</script>',
                "fine.html": '<script type="module">import * as T from "https://esm.example.org/three.js";</script>'})
    assert "imports other files" in export.one_file(site, "mod.html")["reason"]
    inline = export.one_file(site, "inline.html")
    assert not inline["available"] and "Use the folder" in inline["reason"] and inline["external"] == ["cdn.example.com"]
    fine = export.one_file(site, "fine.html")
    assert fine["available"] and fine["external"] == ["esm.example.org"]
    monkeypatch.setattr(export, "MAX_BYTES", 1_000)
    assert "the limit is" in export.one_file(site)["reason"]
    make(site, {"studio.json": '{"run": "python3 server.py"}'})
    assert "its own back end" in export.one_file(site)["reason"]


def test_opening_the_dialog_reads_sizes_and_builds_nothing(site, project, monkeypatch):
    make(site, {"media/film.mp4": b"\x01" * 3_000_001, "film.html": '<video src="media/film.mp4" poster="img/dot.png"></video>'})
    exact = {page: export.one_file(site, page) for page in ("index.html", "film.html")}

    def no_reading(*_args, **_kwargs):
        raise AssertionError("a file was read to be put inside")
    monkeypatch.setattr(export.base64, "b64encode", no_reading)
    for page, built in exact.items():
        told = export.describe(site, project, page)["html"]
        assert "html" not in told and told["available"] is built["available"]
        # The sizes it reports are the sizes the file will have, to the byte.
        assert {key: told[key] for key in ("bytes", "inlined", "embedded", "external", "notes")} == \
               {key: built[key] for key in ("bytes", "inlined", "embedded", "external", "notes")}
    assert exact["film.html"]["bytes"] > 4_000_000
    # Past the limit, the file is refused before any of it is read.
    monkeypatch.setattr(export, "MAX_BYTES", 4_000_000)
    refused = export.one_file(site, "film.html")
    assert not refused["available"] and "the limit is 4 MB" in refused["reason"] and refused["html"] is None


def test_the_folder_of_a_page_says_how_to_open_and_host_it(site, project):
    info = export.folder_info(site, project)
    assert info["available"] and info["run"] is None and info["tools"] == [] and info["needs"] == []
    names = folder(site, project).namelist()
    assert {"index.html", "about.html", "css/app.css", "data/sales.json", "sources/index.json", "scripts/build.py",
            "EXPORT-README.md"} <= set(names) and "run.sh" not in names
    for gone in ("sources/s1.txt", "research/notes.md", "attachments/upload.pdf", "state/app.db", ".env", "config/.env.local"):
        assert gone not in names, gone
    assert not [name for name in names if name.startswith(".git/")]
    assert info["files"] == len(names)
    readme = folder(site, project).read("EXPORT-README.md").decode()
    assert project["name"] in readme and "python3 -m http.server" in readme and "static host" in readme
    assert "`about.html`" in readme and "other people's writing" in readme


def test_the_folder_of_an_app_says_how_to_run_it_and_what_it_will_miss(site, project):
    make(site, {"studio.json": json.dumps({"run": "uv run --with fastapi uvicorn server:app --host 127.0.0.1 --port $PORT"}),
                "server.py": 'import os\nMODEL = os.environ["STUDIO_MODEL_URL"]\nDATA = os.environ.get("STUDIO_DATA_URL")\n'})
    info = export.folder_info(site, project)
    assert info["run"].startswith("uv run") and "uv (https://docs.astral.sh/uv/)" in info["tools"][0]
    assert len(info["needs"]) == 2 and "STUDIO_MODEL_URL" in info["needs"][0] and "STUDIO_DATA_URL" in info["needs"][1]
    archive = folder(site, project)
    script = archive.read("run.sh").decode()
    assert script.startswith("#!/bin/sh") and 'PORT="${PORT:-8000}"' in script
    assert "exec sh -c 'uv run --with fastapi uvicorn server:app --host 127.0.0.1 --port $PORT'" in script
    assert archive.getinfo("run.sh").external_attr >> 16 == 0o755            # it can be started as it is
    readme = archive.read("EXPORT-README.md").decode()
    assert "./run.sh" in readme and "PORT=9000" in readme and "What it used from the studio" in readme
    assert "state/" in readme and "python3 -m http.server" not in readme
    make(site, {"studio.json": json.dumps({"run": "node server.js --name 'my app' --port $PORT"})})
    quoted = folder(site, project).read("run.sh").decode()
    assert "exec sh -c 'node server.js --name '\"'\"'my app'\"'\"' --port $PORT'" in quoted     # quotes in the command survive
    assert export.folder_info(site, project)["tools"] == ["Node.js (https://nodejs.org/)"]
    make(site, {"studio.json": json.dumps({"run": "odd 'unbalanced --port $PORT"})})
    assert export.folder_info(site, project)["tools"] == ["“odd” on your PATH"]                       # never a crash


def test_a_project_brought_in_from_a_folder_has_no_export_folder(site, project):
    attached = {**project, "attach": {"mode": "in-place", "path": "/somewhere"}}
    info = export.folder_info(site, attached)
    assert not info["available"] and "its own repository" in info["reason"]
    with pytest.raises(export.ExportUnavailable):
        export.folder_zip(site, attached, site.parent / "never.zip")
    assert not (site.parent / "never.zip").exists()


async def test_the_routes(client, site, project):
    pid = project["id"]
    options = (await client.get(f"/api/projects/{pid}/export")).json()
    assert options["app"] is False and options["page"] == "index.html" and "about.html" in options["pages"]
    assert options["html"]["available"] and "html" not in options["html"] and options["html"]["bytes"] > 0
    assert options["folder"]["available"] and options["folder"]["files"] > 5
    page = await client.get(f"/api/projects/{pid}/export/page")
    assert page.status_code == 200 and page.headers["content-type"].startswith("text/html")
    assert page.headers["content-disposition"] == 'attachment; filename="Test project.html"' and "h1 { color: teal; }" in page.text
    assert (await client.get(f"/api/projects/{pid}/export/page", params={"page": "about.html"})).text.count("About") == 1
    missing = await client.get(f"/api/projects/{pid}/export/page", params={"page": "nope.html"})
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "unknown_page"
    folder = await client.get(f"/api/projects/{pid}/export/folder")
    assert folder.status_code == 200 and folder.headers["content-type"] == "application/zip"
    assert folder.headers["content-disposition"] == 'attachment; filename="Test project-export.zip"'
    assert "EXPORT-README.md" in zipfile.ZipFile(io.BytesIO(folder.content)).namelist()
    assert not list(Path(tempfile.gettempdir()).glob("studio2-export-*"))         # written to a file, sent, removed
    make(site, {"studio.json": '{"run": "python3 server.py"}'})
    refused = await client.get(f"/api/projects/{pid}/export/page")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "export_unavailable"
    assert (await client.get(f"/api/projects/{pid}/export")).json()["html"]["available"] is False
    assert (await client.get("/api/projects/p_nope/export")).status_code == 404


def test_the_agent_is_told_where_export_is(studio, project):
    context = " ".join((studio.settings.library_dir / "system-prompt.md").read_text().split())   # said once
    assert "Export in the page's menu" in context and "one HTML file" in context


# -- the light and dark switch (CONTRACT.md, "The light and dark switch") ------------------------------
LOOKS = {
    "themed.html": '<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="css/look.css">'
                   '<link rel="stylesheet" href="css/print.css" media="print">'
                   "<style>.a{color:#111}@media (prefers-color-scheme: dark){.a{color:#eee}}</style></head>"
                   '<body><p class="a">Hello</p><a href="deep/inner.html">in</a></body></html>',
    "deep/inner.html": '<!doctype html><html><head><link rel="stylesheet" media="screen and (prefers-color-scheme: dark)" '
                       'href="../css/look.css?v=2"></head><body>Inner</body></html>',
    "css/look.css": '@import "vars.css";\nbody{background:var(--bg) url("../img/dot.png")}\n',
    "css/vars.css": ":root{--bg:#fff}\n/* @media (prefers-color-scheme: dark){ a comment } */\n"
                    '.q::after{content:"@media (prefers-color-scheme: dark){"}\n'
                    "@media (prefers-color-scheme: dark) and (min-width: 600px){:root{--bg:#000}}\n"
                    "@supports (display:grid){@media (prefers-color-scheme:light){.x{color:red}}}\n",
    "css/print.css": "body{color:#000}\n",
    "one-look.html": "<!doctype html><html><head><style>body{color:#222}</style></head><body><p>This page explains "
                     "<code>@media (prefers-color-scheme: dark)</code> and data-theme in words only.</p></body></html>",
    "own.html": '<!doctype html><html><head><style>@media (prefers-color-scheme: dark){body{color:#eee}}'
                '[data-theme="dark"] body{color:#eee}</style></head><body><button id="theme-toggle">Dark</button></body></html>',
    "picture.html": '<!doctype html><html><head></head><body><picture><source srcset="img/dot.png" '
                    'media="(prefers-color-scheme: dark)"><img src="img/dot.png" alt=""></picture></body></html>',
    "function.html": "<!doctype html><html><head><style>:root{color-scheme:light dark}p{color:light-dark(#111,#eee)}</style>"
                     "</head><body><p>x</p></body></html>",
    "asks.html": '<!doctype html><html><head></head><body><script>document.title = matchMedia("(prefers-color-scheme: dark)")'
                 ".matches ? 'd' : 'l';</script></body></html>",
}


def switch_script(html):
    found = re.search(r"<script>(/\* Studio export: the light and dark switch.*?)</script>", html, re.S)
    return found.group(1) if found else None


def test_css_is_read_only_where_it_is_css():
    css = LOOKS["css/vars.css"]
    assert [css[a:b].strip() for _, a, b in export._css_preludes(css)] == \
        ["(prefers-color-scheme: dark) and (min-width: 600px)", "(prefers-color-scheme:light)"]
    dark = export.force_css(css, "dark")
    assert "@media (min-width:0px) and (min-width: 600px){:root{--bg:#000}}" in dark         # the rest of the condition is kept
    assert "@supports (display:grid){@media (max-width:0px){.x{color:red}}}" in dark           # found inside another rule
    assert "/* @media (prefers-color-scheme: dark){ a comment } */" in dark                    # a comment is not a rule
    assert 'content:"@media (prefers-color-scheme: dark){"' in dark                            # nor is a string
    assert "@media (max-width:0px) and (min-width: 600px)" in export.force_css(css, "light")
    renamed = export.force_css('@import url("a.css") (prefers-color-scheme: dark);\n@import \'b.css\';\n.c{background:url(x/*y.png)}', "dark",
                               lambda ref: ref.replace(".css", ".studio-dark.css") if ref == "a.css" else None)
    assert renamed == '@import url("a.studio-dark.css") (min-width:0px);\n@import \'b.css\';\n.c{background:url(x/*y.png)}'
    assert export._css_scheme(css) and not export._css_scheme("body{color:red}") and export._css_looks("p{color:light-dark(#000,#fff)}")
    assert export._copy_ref("css/app.css?v=2#x", "dark") == "css/app.studio-dark.css?v=2#x"


def test_a_page_with_two_looks_gets_the_switch_and_others_do_not(site, tmp_path):
    make(site, LOOKS)
    built = export.one_file(site, "themed.html", start="dark", key="studio-theme:abc")
    assert built["theme"] == {"switch": True, "pages": 1, "reason": None}
    script = switch_script(built["html"])
    assert script and built["html"].count("window.__studioTheme = ") == 1
    assert 'var START = "dark" , KEY = "studio-theme:abc";' in script
    assert built["html"].index("<script>/* Studio export: the light and dark switch") < built["html"].index("<style")   # first in the head
    assert "@media (prefers-color-scheme: dark) and (min-width: 600px)" in built["html"]     # the page's own rules are not rewritten
    if shutil.which("node"):
        source = tmp_path / "switch.js"
        source.write_text(script, "utf-8")
        done = subprocess.run(["node", "--check", str(source)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
    # The size the dialog gives is the size of the file, whichever start is chosen.
    told = export.one_file(site, "themed.html", build=False, key="studio-theme:abc")["bytes"]
    assert {len(export.one_file(site, "themed.html", start=start, key="studio-theme:abc")["html"].encode()) for start in export.STARTS} == {told}
    for page, reason in (("one-look.html", "one_look"), ("own.html", "own_switch")):
        plain = export.one_file(site, page)
        assert plain["theme"] == {"switch": False, "pages": 0, "reason": reason} and switch_script(plain["html"]) is None, page
    for page in ("picture.html", "function.html", "asks.html", "deep/inner.html"):
        assert export.one_file(site, page)["theme"]["switch"] is True, page


def test_the_folder_gets_the_switch_and_prepared_copies_of_its_stylesheets(site, project):
    make(site, LOOKS)
    info = export.folder_info(site, project)
    assert info["theme"] == {"switch": True, "pages": 5, "reason": None}
    archive = folder(site, project)
    names = archive.namelist()
    copies = {"css/look.studio-light.css", "css/look.studio-dark.css", "css/vars.studio-light.css", "css/vars.studio-dark.css"}
    assert {name for name in names if ".studio-" in name} == copies         # print.css has no such rule: no copies
    assert info["files"] == len(names)
    assert info["bytes"] == sum(archive.getinfo(name).file_size for name in names if name != "EXPORT-README.md")
    dark = archive.read("css/look.studio-dark.css").decode()
    assert '@import "vars.studio-dark.css";' in dark and 'url("../img/dot.png")' in dark       # its imports point at the copies
    assert "@media (min-width:0px) and (min-width: 600px)" in archive.read("css/vars.studio-dark.css").decode()
    assert "@media (max-width:0px) and (min-width: 600px)" in archive.read("css/vars.studio-light.css").decode()
    assert archive.read("css/look.css").decode() == LOOKS["css/look.css"]                       # the stylesheet itself is untouched
    page = archive.read("themed.html").decode()
    assert switch_script(page) and f'KEY = "{export.theme_key(project)}"' in page
    assert ('<link rel="stylesheet" href="css/look.css" data-studio-scheme="auto">'
            '<script data-light="css/look.studio-light.css" data-dark="css/look.studio-dark.css">'
            "window.__studioTheme&&window.__studioTheme.copies(document.currentScript)</script>") in page
    assert '<link rel="stylesheet" href="css/print.css" media="print">' in page                 # left as it was
    inner = archive.read("deep/inner.html").decode()        # the link's own media goes with each copy, forced for its look
    assert 'href="../css/look.css?v=2" data-studio-scheme="auto" data-studio-media="screen and (prefers-color-scheme: dark)">' in inner
    assert ('<script data-light="../css/look.studio-light.css?v=2" data-dark="../css/look.studio-dark.css?v=2" '
            'data-media-light="screen and (max-width:0px)" data-media-dark="screen and (min-width:0px)">') in inner
    for page in ("one-look.html", "own.html", "about.html"):
        assert archive.read(page).decode() == (site / page).read_text("utf-8"), page            # a page without the switch is not changed
    readme = archive.read("EXPORT-README.md").decode()
    assert "## Light and dark" in readme and "*.studio-light.css" in readme and "device's own setting" in readme
    # Where it starts goes into the page's script; the rest of the folder is the same.
    export.folder_zip(site, project, site.parent / "dark.zip", "dark")
    started = zipfile.ZipFile(site.parent / "dark.zip")
    assert 'var START = "dark" ,' in started.read("themed.html").decode() and set(started.namelist()) == set(names)
    assert "starts in the dark look" in started.read("EXPORT-README.md").decode()
    # A copy's name that is already taken: that stylesheet is left alone, and nothing is overwritten.
    make(site, {"css/look.studio-dark.css": "/* mine */"})
    taken = folder(site, project)
    assert taken.read("css/look.studio-dark.css").decode() == "/* mine */" and "css/look.studio-light.css" not in taken.namelist()
    assert '<link rel="stylesheet" href="css/look.css">' in taken.read("themed.html").decode()
    # An app's folder is the app's: nothing in it is changed.
    make(site, {"studio.json": '{"run": "python3 server.py"}'})
    app = export.folder_info(site, project)
    assert app["theme"] == {"switch": False, "pages": 0, "reason": "app"}
    assert folder(site, project).read("themed.html").decode() == LOOKS["themed.html"]


async def test_the_routes_take_where_the_file_starts(client, site, project):
    make(site, LOOKS)
    pid = project["id"]
    options = (await client.get(f"/api/projects/{pid}/export", params={"page": "themed.html"})).json()
    assert options["html"]["theme"] == {"switch": True, "pages": 1, "reason": None}
    assert options["folder"]["theme"] == {"switch": True, "pages": 5, "reason": None}
    assert not {"plan", "start", "app", "sources"} & set(options["folder"])
    page = await client.get(f"/api/projects/{pid}/export/page", params={"page": "themed.html", "start": "light"})
    assert page.status_code == 200 and 'var START = "light",' in page.text and len(page.content) == options["html"]["bytes"]
    assert f'KEY = "{export.theme_key(project)}"' in page.text and project["id"] not in page.text      # the project's id is not in the file
    archive = await client.get(f"/api/projects/{pid}/export/folder", params={"start": "dark"})
    assert 'var START = "dark" ,' in zipfile.ZipFile(io.BytesIO(archive.content)).read("themed.html").decode()
    for route in ("page", "folder"):
        refused = await client.get(f"/api/projects/{pid}/export/{route}", params={"start": "blue"})
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "invalid_start", route
    assert not list(Path(tempfile.gettempdir()).glob("studio2-export-*"))


def test_the_switch_script_sits_after_the_charset_and_words_alone_are_not_two_looks(site):
    make(site, {
        "lead.html": '<!doctype html><html><head>\n<!-- a note -->\n<meta charset="utf-8">\n<title>T</title>'
                     "<style>@media (prefers-color-scheme: dark){body{color:#eee}}</style></head><body>x</body></html>",
        "late.html": "<!doctype html><html><head><title>T</title><style>@media (prefers-color-scheme: dark){body{color:#eee}}</style>"
                     '<meta charset="utf-8"></head><body>x</body></html>',
        "words.html": "<!doctype html><html><head></head><body><script>var note = 'prefers-color-scheme is a media feature';"
                      "</script></body></html>",
        "carries.html": "<!doctype html><html><head></head><body><script>var css = '@media (prefers-color-scheme: dark){b{}}';"
                        "</script></body></html>"})
    lead = export.one_file(site, "lead.html")["html"]
    mark = "<script>/* Studio export: the light and dark switch"
    # A browser looks for the charset in the first 1,024 bytes of a file: the script goes after it, before any style.
    assert lead.index('<meta charset="utf-8">') < lead.index(mark) < lead.index("<title>") < lead.index("<style>")
    late = export.one_file(site, "late.html")["html"]       # a charset that does not lead the head: the script stays first
    assert late.index("<head>") < late.index(mark) < late.index("<title>")
    # A charset written in a comment, or in the title's words, is not a tag: nothing is ever put inside either.
    make(site, {"data.json": '{"n": 1}',
                "noted.html": '<!doctype html><html><head><!-- was <meta charset="latin1"> --><title>About <meta charset=x> tags</title>'
                              '<meta charset="utf-8"><style>@media (prefers-color-scheme: dark){body{color:#eee}}</style></head>'
                              '<body><script>fetch("data.json")</script></body></html>'})
    noted = export.one_file(site, "noted.html")["html"]
    real = noted.index('<meta charset="utf-8">')
    assert noted.index("-->") < noted.index("</title>") < real < noted.index("/* Studio export: the page's data files") \
        and real < noted.index(mark) < noted.index("<style>")
    assert '<!-- was <meta charset="latin1"> --><title>About <meta charset=x> tags</title><meta charset="utf-8">' in noted
    assert export.one_file(site, "words.html")["theme"]["reason"] == "one_look"
    assert export.one_file(site, "carries.html")["theme"]["switch"] is True


def test_css_with_the_device_set_also_settles_color_scheme_and_conditional_imports(site):
    css = (":root{color-scheme: light dark}.a{color-scheme:dark light !important}.b{color-scheme:light}"
           "/* color-scheme: light dark */.c{--color-scheme: light dark}.d::after{content:'color-scheme: light dark'}")
    assert export.force_css(css, "dark") == (
        ":root{color-scheme: dark}.a{color-scheme:dark !important}.b{color-scheme:light}"
        "/* color-scheme: light dark */.c{--color-scheme: light dark}.d::after{content:'color-scheme: light dark'}")
    assert export.force_css(css, "light").startswith(":root{color-scheme: light}.a{color-scheme:light !important}")
    # Inside brackets the value ends at the bracket: the copy's brackets stay as they were.
    tested = "@supports (color-scheme: light dark){:root{color-scheme: light dark}}\n@container style(color-scheme: light dark){p{color:red}}\np{color:green}"
    assert export.force_css(tested, "dark") == \
        "@supports (color-scheme: dark){:root{color-scheme: dark}}\n@container style(color-scheme: dark){p{color:red}}\np{color:green}"
    assert export.force_css(":root{color-scheme: var(--scheme)}.a{color-scheme: only light}", "dark") == \
        ":root{color-scheme: var(--scheme)}.a{color-scheme: only light}"
    # A stylesheet that only declares both looks (no rule for the setting) gives the page two looks all the same.
    assert export._css_looks("body{color-scheme:light dark}") and not export._css_looks("/* color-scheme: light dark */body{color-scheme:light}")
    # One file: imports are written as they always were; a later @import is never pushed behind a rule.
    make(site, {"cond.html": '<!doctype html><html><head><link rel="stylesheet" href="css/main.css"></head><body>x</body></html>',
                "css/main.css": '@import "night.css" (prefers-color-scheme: dark);\n@import url("https://fonts.example.org/f.css");\nbody{color:#111}\n',
                "css/night.css": "body{color:#eee}\n"})
    built = export.one_file(site, "cond.html")["html"]
    assert '@import "night.css" (prefers-color-scheme: dark);\n@import url("https://fonts.example.org/f.css");' in built


def test_the_folder_leaves_alone_what_it_cannot_read_or_must_not_touch(site, project, monkeypatch):
    latin = b'<!doctype html><html><head><meta charset="windows-1252"><link rel="stylesheet" href="css/look.css"></head><body>Caf\xe9</body></html>'
    crlf = b'<!doctype html>\r\n<html><head>\r\n<link rel="stylesheet" href="css/look.css">\r\n</head><body>x</body></html>\r\n'
    make(site, {**LOOKS, "latin.html": latin, "crlf.html": crlf,
                "css/odd.css": b"/* caf\xe9 */@media (prefers-color-scheme: dark){body{color:#eee}}",
                "odd.html": '<!doctype html><html><head><link rel="stylesheet" href="css/odd.css"></head><body>x</body></html>',
                "css/bare": "@media (prefers-color-scheme: dark){body{color:#eee}}",
                "alt.html": '<!doctype html><html><head><link rel="alternate stylesheet" title="Night" href="css/look.css">'
                            '<link rel="stylesheet" href="css/bare"><link rel="stylesheet" title="a>b" href="css/look.css">'
                            "<style>@media (prefers-color-scheme: dark){b{color:#eee}}</style></head><body>x</body></html>"})
    archive = folder(site, project)
    assert archive.read("latin.html") == latin                       # not UTF-8: byte for byte, no switch
    assert archive.read("odd.html").decode() == (site / "odd.html").read_text() and "css/odd.studio-dark.css" not in archive.namelist()
    kept_lines = archive.read("crlf.html")                           # its own line ends are kept
    assert kept_lines.count(b"\r\n") == crlf.count(b"\r\n") and kept_lines.endswith(b"\r\n</head><body>x</body></html>\r\n")
    assert kept_lines.startswith(b"<!doctype html>\r\n<html><head>\n<script>") and b"window.__studioTheme" in kept_lines
    alt = archive.read("alt.html").decode()
    assert '<link rel="alternate stylesheet" title="Night" href="css/look.css"><link rel="stylesheet" href="css/bare">' in alt
    assert '<link rel="stylesheet" title="a>b" href="css/look.css">' in alt and switch_script(alt)     # the page's own <style> has two looks
    assert not [name for name in archive.namelist() if name.startswith("css/bare.")]                  # only a .css file gets copies
    # A copy's name taken in another letter case counts as taken (the folder may be unpacked where case does not matter).
    make(site, {"css/Look.Studio-Dark.css": "/* mine */"})
    assert "css/look.studio-light.css" not in folder(site, project).namelist()
    (site / "css/Look.Studio-Dark.css").unlink()
    # Looking at many pages walks the project once, not once a page.
    make(site, {f"many/page{n}.html": LOOKS["themed.html"].replace("css/", "../css/") for n in range(40)})
    walks = []
    real = export.kept
    monkeypatch.setattr(export, "kept", lambda workspace: walks.append(1) or real(workspace))
    assert export.folder_info(site, project)["theme"]["pages"] >= 40 and len(walks) <= 3


def test_a_stylesheet_imported_in_a_style_becomes_a_link_in_the_folder(site, project):
    make(site, {**LOOKS, "imports.html":
                '<!doctype html><html><head><style>\n@import url(https://fonts.example.org/f.css);\n@import "css/look.css" screen;\n'
                '@import "css/print.css";\n.z{color:#123}\n</style>'
                '<style media="print">@import "css/look.css";</style>'
                '<style>@import "css/print.css";\n@import "css/look.css" layer(base);</style></head><body>x</body></html>'})
    page = folder(site, project).read("imports.html").decode()
    # The imports up to the last one with copies become links, in the same order, right before the <style>.
    assert ('<link rel="stylesheet" href="https://fonts.example.org/f.css">'
            '<link rel="stylesheet" href="css/look.css" media="screen" data-studio-scheme="auto" data-studio-media="screen">'
            '<script data-light="css/look.studio-light.css" data-dark="css/look.studio-dark.css" data-media-light="screen" '
            'data-media-dark="screen">window.__studioTheme&&window.__studioTheme.copies(document.currentScript)</script>'
            '<style>\n\n\n@import "css/print.css";\n.z{color:#123}\n</style>') in page
    assert '<style media="print">@import "css/look.css";</style>' in page                       # a <style> with its own media is left
    assert '<style>@import "css/print.css";\n@import "css/look.css" layer(base);</style>' in page   # layer(): cannot be a link
    # Only imports that lead the <style> move: after a rule a browser ignores an @import, and after an
    # `@layer a, b;` a link placed before the <style> would not mean the same. A comment before one is fine.
    late = '<style>p{margin:0} @import "css/look.css";</style>'
    layered = '<style>@layer base, theme;\n@import "css/look.css";</style>'
    noted = '<style>/* the look */ @import "css/look.css";\nb{color:#111}</style>'
    make(site, {"order.html": f"<!doctype html><html><head>{late}{layered}{noted}"
                              "<style>@media (prefers-color-scheme: dark){b{color:#eee}}</style></head><body>x</body></html>",
                "css/scheme.css": "body{color-scheme:light dark;background:light-dark(#fff,#000)}\n",
                "scheme.html": '<!doctype html><html><head><link rel="stylesheet" href="css/scheme.css"></head><body>x</body></html>'})
    archive = folder(site, project)
    order = archive.read("order.html").decode()
    assert late in order and layered in order and noted not in order
    assert '<link rel="stylesheet" href="css/look.css" data-studio-scheme="auto"><script data-light=' in order \
        and "<style>/* the look */ \nb{color:#111}</style>" in order and order.count('data-studio-scheme="auto"') == 1
    # A stylesheet that only declares `color-scheme: light dark` gets copies too, each settled on its look.
    assert archive.read("css/scheme.studio-dark.css").decode() == "body{color-scheme:dark;background:light-dark(#fff,#000)}\n"
    assert 'href="css/scheme.css" data-studio-scheme="auto">' in archive.read("scheme.html").decode()
