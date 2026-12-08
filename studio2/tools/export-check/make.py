"""Makes a small project of pages and exports it both ways, for the real-browser check of the light
and dark switch (CONTRACT.md, "The light and dark switch").

    python make.py <out folder> [<workspace> ...]

It calls the export code directly (no studio runs). In <out>: `one/` holds each page as one HTML file
(and `index-dark.html`, the first page set to start dark), `folder-auto/` and `folder-dark/` the
unzipped folder. Each extra <workspace> (a real project's folder) is exported too, as `real-<n>.html`
and `real-<n>/`. Prints the list of what it made as JSON.
"""

import json
import sys
import zipfile
from pathlib import Path

from studio2_server import export

BASE = """:root{color-scheme:light dark;--bg:#ffffff;--ink:#16161a;--card:#f1f1f4;--accent:#b5500b}
@media (prefers-color-scheme: dark){:root{--bg:#111318;--ink:#ececf1;--card:#1d2027;--accent:#ffb070}}
"""
SITE = """@import "base.css";
/* @media (prefers-color-scheme: dark) { a comment is never a rule } */
body{margin:0;padding:24px;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
.card{background:var(--card);border:1px solid #88888855;padding:12px;border-radius:8px}
a{color:var(--accent)}
@media (prefers-color-scheme: dark) and (min-width: 300px){h1{letter-spacing:1px}}
.note{color:light-dark(#333333,#dddddd)}
@supports (color-scheme: light dark){.note{font-style:normal}}
h1{border-top:3px solid #808080}
"""
HEAD = """<!doctype html><html lang="en"><head><!-- once <meta charset="latin1">, now: --><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
"""
INDEX = HEAD.format(title="Field report") + """<meta name="color-scheme" content="light dark">
<link rel="stylesheet" href="css/site.css">
<style>
.badge{background:#e7eefc;color:#123a8a;padding:2px 8px;border-radius:99px}
@supports (display:grid){@media (prefers-color-scheme: dark){.badge{background:#1b2c52;color:#c9dcff}}}
.frame{border:2px solid #cccccc}
@media (prefers-color-scheme: light){.frame{border-style:dashed}}
@media (prefers-color-scheme: dark){.frame{border-color:#555555}}
</style></head><body>
<h1>Field report</h1><p class="card">A card. <span class="badge">badge</span> <span class="note">note</span></p>
<p class="frame">framed</p>
<picture><source srcset="img/flow-dark.svg" media="(prefers-color-scheme: dark)"><img id="flow" src="img/flow.svg" alt="flow" width="120" height="40"></picture>
<p><input id="field" value="a field"> <a id="next" href="pages/two.html">Page two</a></p>
<p id="said"></p>
<script>
var q = matchMedia("(prefers-color-scheme: dark)");
function say(){ document.getElementById("said").textContent = "script sees: " + (q.matches ? "dark" : "light"); }
q.addEventListener("change", say); say();
</script></body></html>
"""
TWO = HEAD.format(title="Page two") + """<link rel="stylesheet" href="../css/site.css" media="screen">
</head><body><h1>Page two</h1><p class="card">The second page. <span class="note">note</span></p>
<p><a id="back" href="../index.html">Back</a></p></body></html>
"""
CANVAS = HEAD.format(title="Drawn once") + """<link rel="stylesheet" href="css/site.css">
</head><body><h1>Drawn once</h1><canvas id="c" width="60" height="30"></canvas><p id="said"></p>
<script>
var ink = getComputedStyle(document.documentElement).getPropertyValue("--ink").trim();
var pen = document.getElementById("c").getContext("2d"); pen.fillStyle = ink; pen.fillRect(0, 0, 60, 30);
document.getElementById("said").textContent = "drawn with " + ink;
</script></body></html>
"""
ASKS = HEAD.format(title="Asks once") + """<style>
body{background:#ffffff;color:#111111}
@media (prefers-color-scheme: dark){body{background:#101010;color:#eeeeee}}
</style></head><body><h1>Asks once</h1><p id="said"></p>
<script>
document.getElementById("said").textContent = "asked once: " + (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
</script></body></html>
"""
HEADER = HEAD.format(title="A bar on top") + """<style>
body{margin:0;padding:80px 24px;background:#ffffff;color:#111111;font:16px system-ui,sans-serif}
header{position:fixed;top:0;left:0;right:0;height:56px;display:flex;align-items:center;justify-content:space-between;padding:0 12px;background:#eeeeee}
@media (prefers-color-scheme: dark){body{background:#101010;color:#eeeeee}header{background:#222222}a{color:#9cc2ff}}
</style></head><body><header><b>Brand</b><nav><a href="#one">One</a> <a id="last" href="#two">Sources</a></nav></header>
<p id="one">A page with a bar of its own across the top, and a link in its top right corner.</p><p id="two">Two.</p></body></html>
"""
LAST = HEAD.format(title="Its last child") + """<link rel="stylesheet" href="css/site.css">
<style>body > :last-child{background:rgb(255, 0, 0)}</style>
<script>addEventListener("load", function () { document.getElementById("foot").dataset.children = document.body.children.length; });</script>
</head><body><h1>Its last child</h1><p>Text.</p><footer id="foot">The page styles its last child, and counts its children.</footer></body></html>
"""
BODY = HEAD.format(title="Scheme on the body") + """<style>
body{color-scheme:light dark;background:light-dark(#ffffff,#000000);color:light-dark(#111111,#eeeeee)}
</style></head><body><h1>Scheme on the body</h1><p>The page declares its two looks on the body, not the root.</p></body></html>
"""
TYPED = HEAD.format(title="Typed into") + """<link rel="stylesheet" href="css/site.css">
</head><body><h1>Typed into</h1><input id="field"><canvas id="c" width="60" height="30"></canvas><p id="said"></p>
<script>
var ink = getComputedStyle(document.documentElement).getPropertyValue("--ink").trim();
var pen = document.getElementById("c").getContext("2d"); pen.fillStyle = ink; pen.fillRect(0, 0, 60, 30);
document.getElementById("said").textContent = "drawn with " + ink;
</script></body></html>
"""
OUTER = HEAD.format(title="A page inside") + """<link rel="stylesheet" href="css/site.css">
</head><body><h1>A page inside</h1><iframe id="inside" src="asks.html" width="400" height="120"></iframe></body></html>
"""
IMPORTS = HEAD.format(title="Imported in a style") + """<style>
@import "css/site.css";
.extra{color:#123456}
</style></head><body><h1>Imported in a style</h1><p class="card">The stylesheet comes through an @import in the page.</p></body></html>
"""
PLAIN = HEAD.format(title="One look") + """<style>body{background:#fafafa;color:#222222}</style>
</head><body><h1>One look</h1><p>This page has no dark styles.</p></body></html>
"""
OWN = HEAD.format(title="Its own switch") + """<style>
body{background:#ffffff;color:#111111}
@media (prefers-color-scheme: dark){body{background:#101010;color:#eeeeee}}
[data-theme="dark"] body{background:#101010;color:#eeeeee}
</style></head><body><h1>Its own switch</h1>
<button id="theme-toggle" onclick="document.documentElement.dataset.theme = 'dark'">Dark</button></body></html>
"""


def svg(text: str, back: str, ink: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="120" height="40"><rect width="120" height="40" fill="{back}"/>'
            f'<text x="8" y="25" fill="{ink}" font-family="sans-serif">{text}</text></svg>')


FILES = {"index.html": INDEX, "pages/two.html": TWO, "canvas.html": CANVAS, "asks.html": ASKS, "plain.html": PLAIN, "header.html": HEADER,
         "lastchild.html": LAST, "bodyscheme.html": BODY, "typed.html": TYPED, "outer.html": OUTER, "imports.html": IMPORTS,
         "own.html": OWN, "css/base.css": BASE, "css/site.css": SITE,
         "img/flow.svg": svg("light", "#ffffff", "#111111"), "img/flow-dark.svg": svg("dark", "#111318", "#ececf1")}


def unzip(archive: Path, target: Path) -> None:
    with zipfile.ZipFile(archive) as found:
        found.extractall(target)
    archive.unlink()


def main() -> None:
    out = Path(sys.argv[1]).resolve()
    workspace = out / "workspace"
    for name, text in FILES.items():
        (workspace / name).parent.mkdir(parents=True, exist_ok=True)
        (workspace / name).write_text(text, "utf-8")
    project = {"id": "p_exportcheck", "name": "Export check"}
    key = export.theme_key(project)
    made = {"key": key, "one": {}, "real": []}
    (out / "one").mkdir(exist_ok=True)
    for page in ("index.html", "canvas.html", "asks.html", "plain.html", "own.html", "header.html", "lastchild.html",
                 "bodyscheme.html", "typed.html", "imports.html"):
        built = export.one_file(workspace, page, key=key)
        (out / "one" / page).write_text(built["html"], "utf-8")
        made["one"][page] = built["theme"]
    (out / "one" / "index-dark.html").write_text(export.one_file(workspace, "index.html", start="dark", key=key)["html"], "utf-8")
    for start in ("auto", "dark"):
        export.folder_zip(workspace, project, out / "folder.zip", start)
        unzip(out / "folder.zip", out / f"folder-{start}")
    made["folder"] = {key: value for key, value in export.folder_info(workspace, project).items() if key in ("files", "theme")}
    made["folder"]["copies"] = sorted(path.relative_to(out / "folder-auto").as_posix()
                                      for path in (out / "folder-auto").rglob("*.studio-*.css"))
    for number, real in enumerate(sys.argv[2:], 1):
        real = Path(real).resolve()
        its = {"id": f"p_real{number}", "name": f"Real {number}"}
        one = export.one_file(real, key=export.theme_key(its))
        if one["available"]:
            (out / f"real-{number}.html").write_text(one["html"], "utf-8")
        export.folder_zip(real, its, out / "real.zip")
        unzip(out / "real.zip", out / f"real-{number}")
        made["real"].append({"one": f"real-{number}.html" if one["available"] else None, "folder": f"real-{number}/index.html",
                             "theme": one["theme"]})
    print(json.dumps(made))


if __name__ == "__main__":
    main()
