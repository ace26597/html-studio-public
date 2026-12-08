"""Export: take a page or an app out of the studio (CONTRACT.md, "Export").

One HTML file with its styles, scripts, pictures and data inside; or a folder to host or run, with
a note on how. Nothing here publishes anything, and what an export leaves out or still needs is
always said in its answer.
"""

from __future__ import annotations

import base64
import datetime
import functools
import hashlib
import html as entities
import json
import mimetypes
import re
import shlex
import zipfile
from pathlib import Path, PurePosixPath

from . import keyfiles

LEFT_OUT = {".git", "research", "attachments", "template", "notes", "state", "looks", "node_modules", "__pycache__",
            ".venv", ".pytest_cache", ".DS_Store"}
DATA_TYPES = {".json": "application/json", ".csv": "text/csv", ".tsv": "text/tab-separated-values",
              ".txt": "text/plain", ".geojson": "application/geo+json", ".topojson": "application/json",
              ".ndjson": "application/x-ndjson", ".jsonl": "application/x-ndjson", ".xml": "application/xml",
              ".yaml": "application/yaml", ".yml": "application/yaml", ".md": "text/markdown",
              ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
              ".gif": "image/gif", ".webp": "image/webp", ".avif": "image/avif"}
MAX_BYTES = 30_000_000
README = "EXPORT-README.md"

ATTR = re.compile(r"""([^\s"'=<>/]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")
LINK = re.compile(r"<link\b[^>]*>", re.I)
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.I | re.S)
# The parts of a page that are text, not tags: comments, and the insides of the elements whose content the
# browser never reads as markup. A tag written inside them (an HTML string in a script) is left alone.
TEXT = re.compile(r"<!--.*?-->|(<(script|style|textarea|title|xmp)\b[^>]*>)(.*?)(</\2\s*>)", re.I | re.S)
BASE = re.compile(r"<base\b[^>]*>", re.I)
MEDIA = re.compile(r"<(?:img|image|source|video|audio|track|embed|input|object)\b[^>]*>", re.I)
STYLED = re.compile(r"<[a-z][^>]*\bstyle\s*=[^>]*>", re.I)
USE = re.compile(r"<use\b[^>]*>", re.I)
ANCHOR = re.compile(r"<(?:a|iframe)\b[^>]*>", re.I)
CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)'"\s]+))\s*\)""", re.I)
CSS_IMPORT = re.compile(r"""@import\s+(?:url\(\s*)?["']?([^"')\s;]+)["']?\s*\)?\s*;""", re.I)
LOCAL_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)["'](\.{1,2}/[^"']+)["']""")

# The light and dark switch (CONTRACT.md, "The light and dark switch").
THEME_JS = Path(__file__).parent / "static" / "export-theme.js"
STARTS = ("auto", "light", "dark")
NO_THEME = {"switch": False, "pages": 0, "reason": None}
SCHEME = re.compile(r"\(\s*prefers-color-scheme\s*:\s*(dark|light)\s*\)", re.I)
TAG = re.compile(r"<[a-zA-Z][^<>]*>")      # never past the next "<": a page of "<a<a<a…" costs nothing
MEDIA_NAMES = re.compile(r"""\bmedia\s*=\s*(?:"[^"]*prefers-color-scheme[^"]*"|'[^']*prefers-color-scheme[^']*')""", re.I)
# Names a page with a switch of its own tends to carry: such a page gets no second one.
OWN_SWITCH = re.compile(r"data-theme|data-color-scheme|data-bs-theme|theme-?toggle|toggle-?theme|theme-?switch|"
                        r"dark-?mode-?toggle|toggle-?dark-?mode|color-scheme-toggle", re.I)
# CSS read only as far as this needs: comments, strings and unquoted url(…) are stepped over, so an
# `@media` written inside one of them is never taken for a rule.
CSS_SKIP = re.compile(r"""/\*.*?(?:\*/|\Z)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|\burl\(\s*[^"'\s)][^)]*\)?""", re.S | re.I)
CSS_TOKEN = re.compile(CSS_SKIP.pattern + r"""|@(media|import)\b|([{;])""", re.S | re.I)
IMPORT_REF = re.compile(r"""^(\s*(?:url\(\s*)?["']?)([^"')\s;]+)""", re.I)
IMPORT_WHOLE = re.compile(r"""^\s*(?:url\(\s*)?["']?([^"')\s;]+)["']?\s*\)?\s*(.*)$""", re.I | re.S)
COLOR_SCHEME = re.compile(r"((?<![\w-])color-scheme\s*:\s*)([^;{}!()]*)", re.I)      # never past a bracket
# A script that depends on the setting: it asks, or it carries a stylesheet rule for it. The words alone do not count.
SCRIPT_ASKS = re.compile(r"matchMedia\s*\([^)]{0,200}prefers-color-scheme|@media[^{}]{0,200}prefers-color-scheme", re.I)
HEAD_LEAD = r"\s+|<!--.*?-->|<meta\b[^>]*>|<title\b[^>]*>.*?</title\s*>"       # what may come before a head's charset
HEAD_START = re.compile(r"(<head\b[^>]*>)((?:" + HEAD_LEAD + r")*)", re.I | re.S)
HEAD_PIECE = re.compile(HEAD_LEAD, re.I | re.S)

# Answers fetch() and XMLHttpRequest for the files put inside the page; anything else goes to the network as before.
SHIM = """<script>/* Studio export: the page's data files are inside this file. */
(function(){var F=__FILES__,D=__DIR__,real=window.fetch?window.fetch.bind(window):null;
var here=location.href.replace(/[?#].*$/,"").replace(/[^\\/]*$/,"");
function key(input){var u=typeof input==="string"?input:(input&&input.url)||String(input);
if(u.indexOf(here)===0)u=u.slice(here.length);else if(/^[a-z][a-z0-9+.-]*:/i.test(u)||u.indexOf("//")===0)return null;
try{return decodeURIComponent(new URL(u,"https://export.invalid/"+D).pathname.replace(/^\\/+/,""));}catch(e){return null;}}
function bytes(b){var s=atob(b),a=new Uint8Array(s.length);for(var i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return a;}
window.fetch=function(input,init){var k=key(input);
if(k!==null&&Object.prototype.hasOwnProperty.call(F,k)){
return Promise.resolve(new Response(bytes(F[k].b),{status:200,headers:{"Content-Type":F[k].t}}));}
if(!real)return Promise.reject(new TypeError("fetch is not available"));return real(input,init);};
var X=window.XMLHttpRequest;if(X){var P=X.prototype,open=P.open,send=P.send,header=P.setRequestHeader;
P.open=function(method,url){var k=key(url);this.__f=(k!==null&&Object.prototype.hasOwnProperty.call(F,k))?F[k]:null;
if(!this.__f)return open.apply(this,arguments);};
P.setRequestHeader=function(){if(!this.__f)return header.apply(this,arguments);};
P.send=function(){var f=this.__f;if(!f)return send.apply(this,arguments);var x=this,b=bytes(f.b),t=x.responseType||"",text=null;
function txt(){if(text===null)text=new TextDecoder("utf-8").decode(b);return text;}
var body=t==="arraybuffer"?b.buffer:t==="blob"?new Blob([b],{type:f.t}):t==="json"?(function(){try{return JSON.parse(txt());}catch(e){return null;}})():txt();
function set(n,v){Object.defineProperty(x,n,{configurable:true,get:function(){return v;}});}
setTimeout(function(){set("readyState",4);set("status",200);set("statusText","OK");set("response",body);
if(t===""||t==="text")set("responseText",txt());
x.getResponseHeader=function(n){return /^content-type$/i.test(n)?f.t:null;};
x.getAllResponseHeaders=function(){return "content-type: "+f.t+"\\r\\n";};
["readystatechange","load","loadend"].forEach(function(n){x.dispatchEvent(new ProgressEvent(n,{loaded:b.length,total:b.length,lengthComputable:true}));});},0);};}
})();
</script>"""


class ExportUnavailable(Exception):
    """This way out is not available for this project; the message says why, for the person."""


# -- which files ------------------------------------------------------------------------------------
def is_env(parts: tuple[str, ...]) -> bool:
    """A key file, or anything under a folder named like one (keyfiles.py): it never leaves."""
    return keyfiles.is_key_file(tuple(parts))


def kept(workspace: Path) -> list[PurePosixPath]:
    """The project's files an export may hold, as paths from the project's root."""
    root, found = workspace.resolve(), []
    for path in sorted(root.rglob("*")):
        relative = PurePosixPath(path.relative_to(root).as_posix())
        if not path.is_file() or path.is_symlink() or LEFT_OUT & set(relative.parts):
            continue
        if is_env(relative.parts) or relative.suffix in (".pyc", ".pyo"):
            continue
        if relative.parts[0] == "sources" and relative.as_posix() != "sources/index.json":
            continue        # the saved text of sources is other people's writing
        found.append(relative)
    return found


def pages(workspace: Path) -> list[str]:
    return [path.as_posix() for path in kept(workspace) if path.suffix.lower() in (".html", ".htm")]


def _attrs(tag: str) -> dict[str, str]:
    return {name.lower(): next(v for v in values if v is not None) if any(v is not None for v in values) else ""
            for name, *values in ATTR.findall(tag)}


def _is_local(ref: str) -> bool:
    ref = ref.strip()
    return bool(ref) and not re.match(r"(?:[a-z][a-z0-9+.-]*:|//|#)", ref, re.I)


def _srcset(value: str) -> list[tuple[str, str]]:
    """A srcset → [(address, descriptor)], read the way the HTML standard reads it: an address runs to
    the next space, so the commas inside a data: address stay part of it; the descriptor keeps its space."""
    found, at, size = [], 0, len(value)
    while at < size:
        while at < size and (value[at].isspace() or value[at] == ","):
            at += 1
        start = at
        while at < size and not value[at].isspace():
            at += 1
        url = value[start:at]
        if not url:
            break
        if url.endswith(","):
            found.append((url.rstrip(","), ""))
            continue
        start, depth = at, 0
        while at < size and (value[at] != "," or depth):
            depth += {"(": 1, ")": -1}.get(value[at], 0)
            at += 1
        descriptor = value[start:at].strip()
        found.append((url, " " + descriptor if descriptor else ""))
    return found


def _rewrite(tag: str, change) -> str:
    """Changes only the values of a tag's attributes: `change(name, value)` gets each value as the
    browser reads it and answers a new one or None. The rest of the tag, its quotes included, is kept
    as written, so an alt text that happens to repeat an address is never touched."""
    def one(match: re.Match) -> str:
        name = match.group(1)
        raw = next((v for v in match.groups()[1:] if v is not None), "")
        new = change(name.lower(), entities.unescape(raw))
        if new is None or new == entities.unescape(raw):
            return match.group(0)
        quote = "'" if match.group(3) is not None else '"'      # kept: the tag may sit in a script's string
        return f"{name}={quote}{entities.escape(new, quote=True)}{quote}"
    head = re.match(r"<[^\s>/]+", tag)
    at = head.end() if head else 0
    return tag[:at] + ATTR.sub(one, tag[at:])


def _host(ref: str) -> str | None:
    match = re.match(r"(?:https?:)?//([^/?#]+)", ref.strip(), re.I)
    return match.group(1).lower() if match else None


def _type(path: PurePosixPath) -> str:
    return DATA_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def _data_uri(path: Path, relative: PurePosixPath) -> str:
    return f"data:{_type(relative)};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


# -- the light and dark switch ------------------------------------------------------------------------
def _css_preludes(css: str):
    """(kind, start, end) for each `@media` and `@import` of a stylesheet: where the text between the
    keyword and its `{` or `;` sits. Rules inside other rules are found too."""
    at = 0
    while found := CSS_TOKEN.search(css, at):
        at = found.end()
        if not found.group(1):
            continue
        start = at
        while True:
            end = CSS_TOKEN.search(css, at)
            if not end:
                yield found.group(1).lower(), start, len(css)
                return
            at = end.end()
            if end.group(2):
                yield found.group(1).lower(), start, end.start()
                break


def _css_scheme(css: str) -> bool:
    """Whether a stylesheet has a rule for the device's light or dark setting."""
    return "prefers-color-scheme" in css.lower() and any(SCHEME.search(css[a:b]) for _, a, b in _css_preludes(css))


def _both(value: str) -> bool:
    return bool(re.search(r"\blight\b", value, re.I) and re.search(r"\bdark\b", value, re.I))


def _css_declares_both(css: str) -> bool:
    """Whether a stylesheet declares `color-scheme: light dark` somewhere (outside comments and strings):
    what it styles then follows the device, form controls and `light-dark()` with it."""
    if "color-scheme" not in css.lower():
        return False
    at = 0
    for skipped in [*CSS_SKIP.finditer(css), None]:
        piece = css[at:skipped.start()] if skipped else css[at:]
        if any(_both(found.group(2)) for found in COLOR_SCHEME.finditer(piece)):
            return True
        at = skipped.end() if skipped else at
    return False


def _css_looks(css: str) -> bool:
    """Whether a stylesheet gives the page two looks: such a rule, `color-scheme: light dark`, or the
    `light-dark()` function."""
    return "light-dark(" in css.lower() or _css_scheme(css) or _css_declares_both(css)


def _force(query: str, mode: str) -> str:
    """A media query as it reads with the device set to `mode`: the one condition is replaced by one
    that is always true or never true, and the rest is kept."""
    return SCHEME.sub(lambda m: "(min-width:0px)" if m.group(1).lower() == mode else "(max-width:0px)", query)


def force_css(css: str, mode: str, rename=None) -> str:
    """A stylesheet as it reads with the device set to `mode` ("light" or "dark"). `rename(address)`
    answers the new address for a stylesheet an `@import` names, or None to keep it."""
    out, at = [], 0
    for kind, start, end in _css_preludes(css):
        prelude = _force(css[start:end], mode)
        if kind == "import" and rename:
            prelude = IMPORT_REF.sub(lambda m: m.group(1) + (rename(m.group(2)) or m.group(2)), prelude, count=1)
        out += [css[at:start], prelude]
        at = end

    def declared(match: re.Match) -> str:
        # `color-scheme: light dark` follows the device (form controls, light-dark()): with the device set, it is that one.
        value = match.group(2)
        return match.group(1) + mode + value[len(value.rstrip()):] if _both(value) else match.group(0)

    forced, done, at = "".join(out) + css[at:], [], 0
    for skipped in CSS_SKIP.finditer(forced):       # never inside a comment, a string or a url(…)
        done += [COLOR_SCHEME.sub(declared, forced[at:skipped.start()]), skipped.group(0)]
        at = skipped.end()
    return "".join(done) + COLOR_SCHEME.sub(declared, forced[at:])


def theme_key(project: dict) -> str:
    """Where a reader's choice is remembered: one key per project, the same in every export of it."""
    return "studio-theme:" + hashlib.sha256(str(project.get("id") or "").encode("utf-8")).hexdigest()[:10]


@functools.lru_cache(maxsize=1)
def _theme_js() -> str:
    return THEME_JS.read_text("utf-8")


def theme_script(start: str, key: str) -> str:
    """The switch, as a script for the top of a page's head. The same length for every `start`, so the
    size the dialog gives is the size of the file whichever is chosen."""
    code = _theme_js().replace("__START__", json.dumps(start).ljust(7)).replace("__KEY__", json.dumps(key))
    return "<script>" + re.sub(r"</(script)", r"<\\/\1", code, flags=re.I) + "</script>"


def _in_head(html: str, addition: str) -> str:
    """`addition` put first in the page's head (or where a head would start), but after a
    `<meta charset>` that leads it: a browser looks for that in the first 1,024 bytes of a file."""
    head = HEAD_START.search(html)
    if head:
        at = head.end(1)
        for piece in HEAD_PIECE.finditer(head.group(2)):        # the head's leading pieces, one at a time: a
            if piece.group(0)[:5].lower() == "<meta" and re.search(r"\bcharset\b", piece.group(0), re.I):
                at = head.start(2) + piece.end()                # charset in a comment or in the title's text is not a tag
                break
    else:
        start = re.search(r"<html\b[^>]*>", html, re.I)
        at = start.end() if start else (re.match(r"\s*<!doctype[^>]*>", html, re.I) or re.match("", html)).end()
    return html[:at] + "\n" + addition + html[at:]


def _theme(two_looks: bool, own_switch: bool) -> dict:
    if own_switch:
        return {"switch": False, "pages": 0, "reason": "own_switch"}
    return {"switch": True, "pages": 1, "reason": None} if two_looks else {"switch": False, "pages": 0, "reason": "one_look"}


def _copy_ref(ref: str, mode: str) -> str:
    """The address of a stylesheet's prepared copy for `mode`: `app.css` → `app.studio-dark.css`."""
    cut = re.search(r"[?#]", ref)
    path, rest = (ref[:cut.start()], ref[cut.start():]) if cut else (ref, "")
    return f"{path[:-4] if path.lower().endswith('.css') else path}.studio-{mode}.css{rest}"


def _add_attrs(tag: str, extra: dict[str, str]) -> str:
    end = re.search(r"\s*/?\s*>$", tag)
    closing = " />" if "/" in end.group(0) else ">"
    return tag[:end.start()] + "".join(f' {name}="{entities.escape(value, quote=True)}"' for name, value in extra.items()) + closing


class _Page:
    """One page being turned into one file: what it found on the way is kept for the answer.

    `measure`: build it without reading any picture, clip or data file, from their sizes alone. Each
    data: address is only its prefix and `extra` counts the base64 it stands for, so the size comes out
    to the byte and a 300 MB clip costs nothing to describe or to refuse."""

    def __init__(self, workspace: Path, page: str, measure: bool = False, start: str = "auto", key: str = "studio-theme",
                 allowed: set[PurePosixPath] | None = None):
        self.measure, self.extra = measure, 0
        self.start, self.key = start, key
        self.two_looks = self.own_switch = False
        self.theme = dict(NO_THEME)
        self.root = workspace.resolve()
        self.page = PurePosixPath(page)
        self.allowed = set(kept(workspace)) if allowed is None else allowed     # given by a caller that reads many pages
        self.inlined: set[PurePosixPath] = set()
        self.external: set[str] = set()
        self.notes: list[str] = []
        self.missing: set[str] = set()
        self.unheld: set[str] = set()
        self.scripted: set[str] = set()
        self.blocked: str | None = None

    def find(self, ref: str, base: PurePosixPath, quiet: bool = False) -> PurePosixPath | None:
        """A reference in a file under `base` → the project file it names, or None (noted when it
        names nothing, unless `quiet`)."""
        clean = re.split(r"[?#]", ref.strip(), maxsplit=1)[0]
        if not clean:
            return None
        parts: list[str] = [] if clean.startswith("/") else list(base.parts)
        for part in clean.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    return None      # points outside the project
                parts.pop()
            else:
                parts.append(part)
        target = PurePosixPath(*parts) if parts else None
        if target is None or target not in self.allowed:
            if target is not None and not quiet and not re.search(r"\$\{|\{\{|<%", ref):   # not a template string
                self.missing.add(clean)
            return None
        return target

    def uri(self, target: PurePosixPath) -> str:
        if not self.measure:
            return _data_uri(self.root / target, target)
        self.extra += 4 * (((self.root / target).stat().st_size + 2) // 3)
        return f"data:{_type(target)};base64,"

    def text(self, target: PurePosixPath) -> str:
        """A stylesheet or script, read to see what it names; one that alone is over the limit is not read."""
        if self.measure and (size := (self.root / target).stat().st_size) > MAX_BYTES:
            self.extra += size
            return ""
        return (self.root / target).read_text("utf-8", "replace")

    def address(self, ref: str, base: PurePosixPath) -> str:
        """A picture's, clip's or icon's address → a data: address when it names a project file; any
        other address is kept as it is (another site's is noted as still needed)."""
        if not _is_local(ref):
            host = _host(ref)
            if host:
                self.external.add(host)
            return ref
        target = self.find(ref, base)
        if target is None:
            return ref
        self.inlined.add(target)
        return self.uri(target)

    def outside(self, code: str) -> None:
        """The other sites a script imports from (a module's imports, an import map): still needed."""
        for ref in re.findall(r"""["'](https?://[^"'\s]+)["']""", code):
            host = _host(ref)
            if host:
                self.external.add(host)

    def see(self, text: str, kind: str) -> None:
        """Notes whether a piece of the page gives it two looks, or carries a switch of its own.
        `kind`: "css", "script", or "tags" (markup: only its tags are read, never its words)."""
        if kind == "tags":
            tags = TAG.findall(text)
            self.own_switch = self.own_switch or any(OWN_SWITCH.search(tag) for tag in tags)
            self.two_looks = self.two_looks or any(MEDIA_NAMES.search(tag) for tag in tags)
            return
        self.own_switch = self.own_switch or bool(OWN_SWITCH.search(text))
        self.two_looks = self.two_looks or (_css_looks(text) if kind == "css" else bool(SCRIPT_ASKS.search(text)))

    def css(self, text: str, base: PurePosixPath, depth: int = 0) -> str:
        self.see(text, "css")

        def imported(match: re.Match) -> str:
            ref = match.group(1)
            if not _is_local(ref):
                self.external.add(_host(ref) or ref)
                return match.group(0)
            target = self.find(ref, base)
            if target is None or depth >= 3:
                return match.group(0)
            self.inlined.add(target)
            return self.css(self.text(target), target.parent, depth + 1)

        def url(match: re.Match) -> str:
            ref = next(group for group in match.groups() if group is not None)
            if not _is_local(ref):
                host = _host(ref)
                if host:
                    self.external.add(host)
                return match.group(0)
            target = self.find(ref, base)
            if target is None:
                return match.group(0)
            self.inlined.add(target)
            return f'url("{self.uri(target)}")'

        return CSS_URL.sub(url, CSS_IMPORT.sub(imported, text))

    def markup_in(self, code: str, base: PurePosixPath) -> None:
        """A script that builds markup naming the project's pictures (`'<img src="a.png">'`): those cannot
        go inside without editing the script, which could break it, so they are only noted."""
        for tag in MEDIA.findall(code) + STYLED.findall(code):
            for name, value in _attrs(tag.replace('\\"', '"').replace("\\'", "'")).items():
                if name == "srcset":
                    refs = [url for url, _ in _srcset(value)]
                elif name == "style":
                    refs = [next(g for g in m.groups() if g is not None) for m in CSS_URL.finditer(value)]
                elif name in ("src", "poster", "href", "data"):
                    refs = [value]
                else:
                    continue
                for ref in refs:
                    ref = ref.strip("\\\"'` ")
                    if _is_local(ref) and (target := self.find(ref, base, quiet=True)) is not None:
                        self.scripted.add(target.as_posix())

    def where(self, html: str) -> PurePosixPath:
        """The folder the page's relative addresses start from: its own, or a `<base href>` inside the
        project. A base elsewhere (another site, outside the project) is noted and the page's folder kept."""
        here = self.page.parent
        found = next((m.group(0) for part, text in _parts(html) if part == "tags" for m in [BASE.search(text)] if m), None)
        href = _attrs(found).get("href", "").strip() if found else ""
        if not href:
            return here
        folder = href.split("?")[0].split("#")[0]
        folder = folder[:folder.rfind("/") + 1]
        parts: list[str] | None = [] if folder.startswith("/") else list(here.parts)
        for part in folder.split("/"):
            if part == "..":
                if not parts:
                    parts = None
                    break
                parts.pop()
            elif part not in ("", "."):
                parts.append(part)
        if not _is_local(href) or parts is None:
            self.notes.append(f"The page sets <base href=\"{href}\">, which is not a folder of the project: its "
                              "relative addresses were read from the page's own folder, so they may differ from what "
                              "a browser loads. Use the folder.")
            return here
        return PurePosixPath(*parts) if parts else PurePosixPath(".")

    def build(self) -> str:
        html = (self.root / self.page).read_text("utf-8", "replace")
        base = self.where(html)

        def link(match: re.Match) -> str:
            tag, attrs = match.group(0), _attrs(match.group(0))
            rel, href = attrs.get("rel", "").lower().split(), attrs.get("href", "")
            if not href:
                return tag
            icon = any("icon" in word for word in rel)       # icon, apple-touch-icon, mask-icon
            if not _is_local(href):
                if "stylesheet" in rel or icon or "preload" in rel:
                    self.external.add(_host(href) or href)
                return tag
            target = self.find(href, base)
            if target is None:
                return tag
            if "stylesheet" in rel:
                self.inlined.add(target)
                media = f' media="{attrs["media"]}"' if attrs.get("media") else ""
                sheet = self.css(self.text(target), target.parent)
                return f"<style{media}>\n{sheet.replace('</style', '<\\/style')}\n</style>"
            if icon:
                return _rewrite(tag, lambda name, value: self.address(value, base) if name == "href" else None)
            return tag

        def script(whole: str, attrs_text: str, body: str) -> str:
            attrs = _attrs("<script " + attrs_text + ">")
            src = attrs.get("src", "")
            kind = attrs.get("type", "").lower()
            if not src:
                self.see(body, "script")
                if kind in ("module", "importmap"):
                    self.outside(body)
                if kind == "module" and LOCAL_IMPORT.search(body):
                    self.blocked = ("The page's own script imports other files of the project, which a browser "
                                    "will not load for a page opened from a file. Use the folder.")
                self.markup_in(body, base)
                return whole
            if not _is_local(src):
                self.external.add(_host(src) or src)
                return whole
            target = self.find(src, base)
            if target is None:
                return whole
            code = self.text(target)
            self.see(code, "script")
            self.outside(code)
            if kind == "module" and LOCAL_IMPORT.search(code):
                self.blocked = (f"{target} is a module that imports other files of the project, which one file "
                                "cannot hold. Use the folder.")
                return whole
            self.markup_in(code, base)
            self.inlined.add(target)
            kept_attrs = re.sub(r"""\s*\bsrc\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", "", attrs_text, flags=re.I)
            return f"<script{kept_attrs}>\n{re.sub(r'</(script)', r'<\\/\1', code, flags=re.I)}\n</script>"

        def media(match: re.Match) -> str:
            # A screen at 2x (every Mac and phone) loads the srcset candidate, not src: each one goes inside,
            # with its descriptor. Browsers take data: addresses in a srcset (an address runs to a space).
            element = re.match(r"<([a-z]+)", match.group(0), re.I).group(1).lower()

            def change(name: str, value: str) -> str | None:
                if not value.strip():
                    return None
                if name == "srcset":
                    return ", ".join(self.address(url, base) + descriptor for url, descriptor in _srcset(value))
                if name in ("src", "poster") or (element == "object" and name == "data") \
                        or (element == "image" and name in ("href", "xlink:href")):
                    return self.address(value, base)
                return None
            return _rewrite(match.group(0), change)

        def styled(match: re.Match) -> str:
            return _rewrite(match.group(0), lambda name, value: self.css(value, base) if name == "style" else None)

        def use(match: re.Match) -> str:
            # An SVG <use> of another file cannot be loaded by a page opened from a file, nor from a data:
            # address (browsers refuse both), so it is said rather than changed.
            for name, value in _attrs(match.group(0)).items():
                if name in ("href", "xlink:href") and _is_local(value) and not value.startswith("#"):
                    target = self.find(value, base)
                    if target is not None:
                        self.unheld.add(target.as_posix())
            return match.group(0)

        # Tags are changed only where they are tags: never inside a script, a style, a textarea, a title or a
        # comment, where `<div style=\"…\">` is a string of a script and a rewrite would break it.
        out, anchors = [], []
        for part, text in _parts(html):
            if part == "tags":
                self.see(text, "tags")
                for pattern, change in ((LINK, link), (MEDIA, media), (STYLED, styled), (USE, use)):
                    text = pattern.sub(change, text)
                anchors += ANCHOR.findall(text)
            elif part == "script":
                match = SCRIPT.fullmatch(text)
                text = script(text, match.group(1), match.group(2)) if match else text
            elif part == "style":
                opening, inside, closing = TEXT.fullmatch(text).group(1, 3, 4)
                self.see(opening, "tags")
                text = opening + self.css(inside, base) + closing
            out.append(text)
        html = "".join(out)

        others = set()
        for tag in anchors:
            ref = _attrs(tag).get("href") or _attrs(tag).get("src") or ""
            if _is_local(ref) and re.search(r"\.html?(?:[?#]|$)", ref, re.I):
                target = self.find(ref, base)
                if target is not None and target != self.page:
                    others.add(target.as_posix())
        if others:
            self.notes.append(f"It links to {len(others)} other page{'s' if len(others) != 1 else ''} of the project "
                              f"({', '.join(sorted(others)[:4])}{'…' if len(others) > 4 else ''}), which are not in "
                              "the file. Use the folder to keep them together.")
        if self.unheld:
            self.notes.append(f"Its SVG <use> names {', '.join(sorted(self.unheld)[:4])}, which a page opened from "
                              "a file cannot load: those drawings will be missing. Use the folder, or put the "
                              "drawing inside the page.")
        if self.scripted:
            self.notes.append(f"A script of the page builds markup naming {', '.join(sorted(self.scripted)[:4])}"
                              f"{'…' if len(self.scripted) > 4 else ''}: those are not inside the file (changing "
                              "the script could break it), so they will be missing when it is opened. Use the folder.")
        for name in sorted(self.missing)[:5]:
            self.notes.append(f"The page names “{name}”, which is not among the project's files.")

        files = {}
        for path in sorted(self.allowed):
            if path.suffix.lower() in DATA_TYPES and path not in self.inlined and path != self.page:
                size = (self.root / path).stat().st_size
                if self.measure:        # base64 has no character JSON escapes: its length is all it adds
                    self.extra += 4 * ((size + 2) // 3)
                    files[path.as_posix()] = {"t": _type(path), "b": "", "n": size}
                else:
                    files[path.as_posix()] = {"t": _type(path), "n": size,
                                              "b": base64.b64encode((self.root / path).read_bytes()).decode("ascii")}
        self.embedded = {"files": len(files), "bytes": sum(item.pop("n") for item in files.values())}
        if files:
            folder = "" if str(base) == "." else base.as_posix() + "/"
            shim = SHIM.replace("__FILES__", json.dumps(files, separators=(",", ":")).replace("<", "\\u003c")) \
                       .replace("__DIR__", json.dumps(folder))
            html = _in_head(html, shim)
        # Every style of the page is inside it now, where its own script can read the rules: the switch
        # needs nothing prepared (CONTRACT.md, "The light and dark switch").
        self.theme = _theme(self.two_looks, self.own_switch)
        if self.theme["switch"]:
            html = _in_head(html, theme_script(self.start, self.key))
        stamp = datetime.date.today().isoformat()
        banner = (f"<!-- Exported from Studio on {stamp} as one file: its styles, scripts, pictures and data are inside."
                  + (f" It still loads from: {', '.join(sorted(self.external))}." if self.external else "") + " -->\n")
        doctype = re.match(r"\s*<!doctype[^>]*>\s*", html, re.I)
        at = doctype.end() if doctype else 0
        return html[:at] + banner + html[at:]


def _parts(html: str) -> list[tuple[str, str]]:
    """The page cut into ("tags", markup), ("script", element), ("style", element) and ("text", a
    comment or a textarea, title or xmp element) in order; joined again they are the page."""
    found, at = [], 0
    for match in TEXT.finditer(html):
        found.append(("tags", html[at:match.start()]))
        name = (match.group(2) or "").lower()
        found.append((name if name in ("script", "style") else "text", match.group(0)))
        at = match.end()
    found.append(("tags", html[at:]))
    return found


def one_file(workspace: Path, page: str = "index.html", build: bool = True, start: str = "auto",
             key: str = "studio-theme") -> dict:
    """→ {available, reason, html, bytes, inlined, embedded, external, notes, theme} for one page. It
    is measured first from file sizes, and refused past the limit before a byte is put inside; `build`
    False stops there (the dialog only shows what the file would be). `start` and `key`: where the
    light and dark switch starts and where it remembers a choice."""
    empty = {"available": False, "reason": None, "html": None, "bytes": 0, "inlined": 0,
             "embedded": {"files": 0, "bytes": 0}, "external": [], "notes": [], "theme": dict(NO_THEME)}
    if (workspace / "studio.json").is_file():
        return {**empty, "reason": "This project has its own back end, and its pages need that server. "
                                   "Use the folder: it says how to run the app."}
    if PurePosixPath(page) not in set(kept(workspace)) or PurePosixPath(page).suffix.lower() not in (".html", ".htm"):
        return {**empty, "reason": f"There is no page at {page} in this project."}
    measured = _Page(workspace, page, measure=True, start=start, key=key)
    size = len(measured.build().encode("utf-8")) + measured.extra
    answer = {**empty, "inlined": len(measured.inlined), "embedded": measured.embedded,
              "external": sorted(measured.external), "notes": measured.notes, "bytes": size, "theme": measured.theme}
    if measured.blocked:
        return {**answer, "reason": measured.blocked}
    if size > MAX_BYTES:
        return {**answer, "reason": f"As one file this page would be {size / 1e6:.0f} MB (the limit is "
                                    f"{MAX_BYTES // 1_000_000} MB). Use the folder."}
    if not build:
        return {**answer, "available": True}
    html = _Page(workspace, page, start=start, key=key).build()
    return {**answer, "available": True, "html": html, "bytes": len(html.encode("utf-8"))}


# -- a folder to host or run --------------------------------------------------------------------------
TOOLS = {"uv": "uv (https://docs.astral.sh/uv/): it fetches Python and the app's packages by itself",
         "npm": "Node.js with npm (https://nodejs.org/)", "npx": "Node.js with npm (https://nodejs.org/)",
         "node": "Node.js (https://nodejs.org/)", "python": "Python 3", "python3": "Python 3",
         "deno": "Deno (https://deno.com/)", "bun": "Bun (https://bun.sh/)"}
NEEDS = {
    "STUDIO_MODEL_URL": "the studio's model address (STUDIO_MODEL_URL, STUDIO_TOKEN): its calls to a language model "
                        "will fail until you point it at a model API of your own",
    "STUDIO_DATA_URL": "a data source attached in the studio (STUDIO_DATA_URL): it will have to connect to that "
                       "database itself",
    "STUDIO_PROJECT_URL": "the project's own address in the studio (STUDIO_PROJECT_URL)",
    "STUDIO_PROJECT_ID": "the project's id in the studio (STUDIO_PROJECT_ID)",
}
CODE = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", ".sh", ".toml", ".html"}


def _run_command(workspace: Path) -> str | None:
    try:
        run = json.loads((workspace / "studio.json").read_text("utf-8")).get("run")
    except (OSError, ValueError, AttributeError):
        return None
    return run.strip() if isinstance(run, str) and run.strip() else None


THEME_READ = 5_000_000      # a page or stylesheet larger than this is not read for the switch


def folder_theme(workspace: Path, start: str = "auto", key: str = "studio-theme") -> dict:
    """What the light and dark switch changes in the folder of a project without a back end
    (CONTRACT.md, "The light and dark switch") → {pages: {path: new text}, copies: {path: text},
    own: how many pages have a switch of their own}. A page opened from a file cannot read the rules
    of a stylesheet next to it, so each stylesheet with a rule for the setting gets two prepared
    copies, and the page's switch loads them after the stylesheet with one of the three on.

    A page or stylesheet that is not UTF-8, or is very large, is never read as text: it goes into the
    folder byte for byte, without the switch."""
    root, allowed = workspace.resolve(), set(kept(workspace))
    names = {path.as_posix().lower() for path in allowed}
    finder = _Page(workspace, "index.html", allowed=allowed)
    texts: dict[PurePosixPath, str] = {}

    def text_of(path: PurePosixPath) -> str | None:
        file = root / path
        if file.stat().st_size > THEME_READ:
            return None
        try:
            return file.read_bytes().decode("utf-8")        # bytes, so line ends come back as they were
        except UnicodeDecodeError:
            return None

    def read(path: PurePosixPath) -> str:
        """A stylesheet's or script's text, kept while the folder is looked at ("" when it cannot be read)."""
        if path not in texts:
            texts[path] = text_of(path) or ""
        return texts[path]

    def imports(sheet: PurePosixPath) -> list[PurePosixPath]:
        css, found = read(sheet), []
        for kind, a, b in _css_preludes(css):
            ref = IMPORT_REF.match(css[a:b]) if kind == "import" else None
            target = finder.find(ref.group(2), sheet.parent, quiet=True) if ref and _is_local(ref.group(2)) else None
            if target is not None:
                found.append(target)
        return found

    def reach(sheet: PurePosixPath) -> list[PurePosixPath]:
        """The stylesheet and every stylesheet of the project it imports, however far down."""
        found, queue = [], [sheet]
        while queue:
            one = queue.pop()
            if one not in found:
                found.append(one)
                queue += imports(one)
        return found

    ready: dict[PurePosixPath, bool] = {}

    def prepared(sheet: PurePosixPath) -> bool:
        """Whether this stylesheet gets copies: it is a `.css` file with a rule for the setting or a
        `color-scheme` naming both looks, in it or in one it imports, and the copies' names are free
        (in any letter case: the folder may be unpacked on a disk that does not tell them apart)."""
        if sheet not in ready:
            ready[sheet] = sheet.suffix.lower() == ".css" and any(
                _css_scheme(read(one)) or _css_declares_both(read(one)) for one in reach(sheet)) and not any(
                _copy_ref(sheet.as_posix(), mode).lower() in names for mode in ("light", "dark"))
        return ready[sheet]

    pages: dict[PurePosixPath, str] = {}
    wanted: set[PurePosixPath] = set()
    own = 0
    for path in sorted(allowed):
        if path.suffix.lower() not in (".html", ".htm"):
            continue
        html = text_of(path)
        if html is None:
            continue
        page = _Page(workspace, path.as_posix(), allowed=allowed)
        base = page.where(html)
        parts = _parts(html)

        def sheet_of(tag: str) -> PurePosixPath | None:
            """The project's stylesheet a <link> loads; None for anything else, an alternate stylesheet
            (a browser does not apply it) and a tag cut short by a `>` inside one of its values."""
            attrs = _attrs(tag)
            rel = attrs.get("rel", "").lower().split()
            if "stylesheet" not in rel or "alternate" in rel or not _is_local(attrs.get("href", "")):
                return None
            if tag.count('"') % 2 or tag.count("'") % 2:
                return None
            return page.find(attrs["href"], base, quiet=True)

        def style_imports(inside: str) -> list[tuple[int, int, str, str, PurePosixPath | None]]:
            """The leading `@import`s of a <style> that can be written as <link>s instead, in order:
            (start, end, address, condition, the project's stylesheet or None). It stops at the first
            one that cannot (layer() or supports()), so the order the stylesheets apply in is kept."""
            found, at = [], 0
            for kind, a, b in _css_preludes(inside):
                begin = a - len("@import")
                # Only what leads the <style>: after a rule a browser ignores an @import, and after an
                # `@layer a, b;` or `@charset` a link placed before the <style> would not mean the same.
                if kind != "import" or CSS_SKIP.sub("", inside[at:begin]).strip() or inside[b:b + 1] != ";":
                    break
                whole = IMPORT_WHOLE.match(inside[a:b])
                if not whole or re.search(r"\b(?:layer|supports)\b", whole.group(2), re.I) or re.search(r"[<>\"']", whole.group(2)):
                    break
                ref = whole.group(1)
                target = page.find(ref, base, quiet=True) if _is_local(ref) else None
                found.append((begin, b + 1, ref, whole.group(2).strip(), target))
                at = b + 1
            return found

        for part, text in parts:
            if part == "tags":
                page.see(text, "tags")
                for tag in LINK.findall(text):
                    for sheet in reach(target) if (target := sheet_of(tag)) is not None else ():
                        page.see(read(sheet), "css")
            elif part == "style":
                opening, inside = TEXT.fullmatch(text).group(1, 3)
                page.see(opening, "tags")
                page.see(inside, "css")
                for *_, target in style_imports(inside):
                    for sheet in reach(target) if target is not None else ():
                        page.see(read(sheet), "css")
            elif part == "script":
                found = SCRIPT.fullmatch(text)
                src = _attrs("<script " + found.group(1) + ">").get("src", "") if found else ""
                target = page.find(src, base, quiet=True) if src and _is_local(src) else None
                page.see(read(target) if target is not None else found.group(2) if found and not src else "", "script")
        if page.own_switch:
            own += 1
        if page.own_switch or not page.two_looks:
            continue

        def marked(tag: str, target: PurePosixPath) -> str:
            # The link is kept and marked. The script after it has the switch write the two copies into
            # the page as it is read, so they hold scripts back as the stylesheet does (a link whose
            # media is changed later would not: see copies() in export-theme.js).
            wanted.update(one for one in reach(target) if prepared(one))
            attrs = _attrs(tag)
            media, extra = attrs.get("media"), {"data-studio-scheme": "auto"}
            data = {f"data-{mode}": _copy_ref(attrs["href"], mode) for mode in ("light", "dark")}
            if media is not None:
                extra["data-studio-media"] = media
                data.update({f"data-media-{mode}": _force(media, mode) for mode in ("light", "dark")})
            return (_add_attrs(tag, extra) + _add_attrs("<script>", data)
                    + "window.__studioTheme&&window.__studioTheme.copies(document.currentScript)</script>")

        def link(match: re.Match) -> str:
            tag = match.group(0)
            target = sheet_of(tag)
            return marked(tag, target) if target is not None and prepared(target) else tag

        def style(text: str) -> str:
            # A <style> that @imports a stylesheet with copies: from a file, the rules of an imported
            # stylesheet cannot be read either. Its leading imports become <link>s right before it, which
            # apply in the same order, and the ones with copies are marked like any other link.
            opening, inside, closing = TEXT.fullmatch(text).group(1, 3, 4)
            found = style_imports(inside)
            if "media" in _attrs(opening) or not any(target is not None and prepared(target) for *_, target in found):
                return text
            while found and not (found[-1][4] is not None and prepared(found[-1][4])):
                found.pop()                 # nothing after the last one with copies needs to move
            links, rest, at = [], [], 0
            for begin, end, ref, media, target in found:
                tag = f'<link rel="stylesheet" href="{entities.escape(ref, quote=True)}"' \
                      + (f' media="{entities.escape(media, quote=True)}"' if media else "") + ">"
                links.append(marked(tag, target) if target is not None and prepared(target) else tag)
                rest.append(inside[at:begin])
                at = end
            return "".join(links) + opening + "".join(rest) + inside[at:] + closing

        changed = "".join(LINK.sub(link, text) if part == "tags" else style(text) if part == "style" else text
                          for part, text in parts)
        pages[path] = _in_head(changed, theme_script(start, key))

    copies: dict[PurePosixPath, str] = {}
    for sheet in sorted(wanted):
        def rename(ref: str, sheet: PurePosixPath = sheet, mode: str = "") -> str | None:
            target = finder.find(ref, sheet.parent, quiet=True) if _is_local(ref) else None
            return _copy_ref(ref, mode) if target is not None and prepared(target) else None
        for mode in ("light", "dark"):
            copies[PurePosixPath(_copy_ref(sheet.as_posix(), mode))] = force_css(
                read(sheet), mode, lambda ref, mode=mode, rename=rename: rename(ref, mode=mode))
    return {"pages": pages, "copies": copies, "own": own}


def folder_info(workspace: Path, project: dict, start: str = "auto") -> dict:
    """→ {available, reason, files, bytes, run, tools, needs, theme}, and for the archive: `plan`
    (what the light and dark switch changes) and `start`."""
    if project.get("attach"):
        return {"available": False, "reason": "This project was brought in from a folder on this computer, which is "
                                              "its own repository. Everything (.zip) still gives you its files.",
                "files": 0, "bytes": 0, "run": None, "tools": [], "needs": [], "theme": dict(NO_THEME)}
    files = kept(workspace)
    root = workspace.resolve()
    is_app = (workspace / "studio.json").is_file()
    run = _run_command(workspace) if is_app else None
    tools, needs = [], []
    if run:
        try:
            words = shlex.split(run)
        except ValueError:      # a command the shell would not take either: name its first word as written
            words = run.split()
        first = (words or [""])[0].rsplit("/", 1)[-1]
        tools = [TOOLS.get(first, f"“{first}” on your PATH")]
        text = ""
        for path in files:
            if path.suffix.lower() in CODE and (root / path).stat().st_size < 2_000_000:
                text += (root / path).read_text("utf-8", "replace")
        needs = [sentence for name, sentence in NEEDS.items() if name in text]
    # An app's pages are the app's to serve: only a project of pages gets the switch.
    plan = {"pages": {}, "copies": {}, "own": 0} if is_app else folder_theme(workspace, start, theme_key(project))
    count = len(plan["pages"])
    theme = {"switch": count > 0, "pages": count,
             "reason": None if count else "app" if is_app else "own_switch" if plan["own"] else "one_look"}
    added = {**plan["pages"], **plan["copies"]}
    size = sum((root / path).stat().st_size for path in files if path not in added) \
        + sum(len(text.encode("utf-8")) for text in added.values())
    return {"available": True, "reason": None, "files": len(files) + 1 + bool(run) + len(plan["copies"]),
            "sources": PurePosixPath("sources/index.json") in files,
            "bytes": size, "run": run, "tools": tools, "needs": needs,
            "app": is_app, "theme": theme, "plan": plan, "start": start}


def readme(project: dict, info: dict, page_list: list[str]) -> str:
    stamp = datetime.date.today().isoformat()
    lines = [f"# {project.get('name') or 'Exported project'}", "",
             f"Exported from Studio on {stamp}. This folder is the whole project; it needs nothing from the studio "
             "to open, host or run.", ""]
    if info.get("app"):
        lines += ["## Run it", ""]
        if info["run"]:
            lines += ["You need: " + "; ".join(info["tools"]) + ".", "", "```sh", "./run.sh            # then open http://127.0.0.1:8000/",
                      "PORT=9000 ./run.sh  # another port", "```", "",
                      "`run.sh` runs the same command the studio ran (it is in `studio.json`):", "",
                      "```sh", info["run"], "```", "",
                      "It listens on this computer only (127.0.0.1). To put it on a server, run it there behind "
                      "whatever that host uses to serve apps, and give it the port in `PORT`."]
        else:
            lines += ["`studio.json` says how the studio started this app; start it the same way."]
        if info["needs"]:
            lines += ["", "## What it used from the studio", "", "These will not be there outside it:", ""]
            lines += [f"- {need}." for need in info["needs"]]
        lines += ["", "## What is not here", "",
                  "Anything the app saved while it ran in the studio (`state/`) was left out: it starts empty."]
    else:
        main = "index.html" if "index.html" in page_list else (page_list[0] if page_list else "index.html")
        lines += ["## Open it", "",
                  f"Open `{main}` in a browser. If the page loads data files and shows nothing when opened from a "
                  "double click, serve the folder instead (a browser does not let a page read files next to it):", "",
                  "```sh", "python3 -m http.server 8000   # in this folder, then open http://127.0.0.1:8000/", "```", "",
                  "## Host it", "",
                  "It is a static site: upload the folder as it is to any static host (GitHub Pages, Netlify, "
                  "Cloudflare Pages, an S3 bucket, any web server's public folder). There is nothing to build."]
        if len(page_list) > 1:
            lines += ["", f"Pages: {', '.join(f'`{name}`' for name in page_list[:12])}."]
        if info.get("theme", {}).get("switch"):
            starts = {"light": "It starts in the light look on every device",
                      "dark": "It starts in the dark look on every device"}.get(info.get("start"), "It starts in the device's own setting")
            lines += ["", "## Light and dark", "",
                      "A page with a light and a dark look has a round button at its top right that switches between "
                      f"them. {starts}; a choice is remembered on that device."]
            if info.get("plan", {}).get("copies"):
                lines += ["", "The files named `*.studio-light.css` and `*.studio-dark.css` are copies of a stylesheet "
                              "made for that button: a browser does not let a page opened from a file read the rules of "
                              "a stylesheet next to it. If you edit a stylesheet, make the same change in its two "
                              "copies, or export again from the studio."]
    lines += ["", "## Left out on purpose", "", "Working notes, attachments and version history."
              + (" Also the saved text of the sources the page cites: that text is other people's writing, and "
                 "`sources/index.json` lists each source with its address." if info.get("sources") else "")]
    return "\n".join(lines) + "\n"


RUN_SH = """#!/bin/sh
# Starts this app the way the studio did. PORT is 8000 unless you set it.
cd "$(dirname "$0")" || exit 1
PORT="${PORT:-8000}"; export PORT
HOST="${HOST:-127.0.0.1}"; export HOST
echo "Starting on http://127.0.0.1:$PORT/  (Ctrl-C stops it)"
exec sh -c __RUN__
"""


def folder_zip(workspace: Path, project: dict, target: Path, start: str = "auto") -> None:
    """Writes the archive to `target`, a file, one project file at a time: a project with a rendered
    video of hundreds of MB never sits in memory whole. `start`: where the light and dark switch starts."""
    info = folder_info(workspace, project, start)
    if not info["available"]:
        raise ExportUnavailable(info["reason"])
    root = workspace.resolve()
    plan = info["plan"]
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in kept(workspace):
            if path in plan["pages"]:       # the page with the switch in it; its date and rights are the file's
                entry = zipfile.ZipInfo.from_file(root / path, path.as_posix())
                entry.compress_type = zipfile.ZIP_DEFLATED
                archive.writestr(entry, plan["pages"][path])
            else:
                archive.write(root / path, path.as_posix())
        for path, text in plan["copies"].items():
            entry = zipfile.ZipInfo(path.as_posix(), date_time=datetime.datetime.now().timetuple()[:6])
            entry.external_attr = 0o644 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, text)
        note = zipfile.ZipInfo(README, date_time=datetime.datetime.now().timetuple()[:6])
        note.external_attr = 0o644 << 16
        note.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(note, readme(project, info, pages(workspace)))
        if info["run"]:
            entry = zipfile.ZipInfo("run.sh", date_time=datetime.datetime.now().timetuple()[:6])
            entry.external_attr = 0o755 << 16
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, RUN_SH.replace("__RUN__", shlex.quote(info["run"])))


def describe(workspace: Path, project: dict, page: str = "index.html") -> dict:
    """What `GET …/export` answers."""
    listing = pages(workspace)
    html = one_file(workspace, page, build=False, key=theme_key(project))    # sizes only: opening the dialog builds nothing
    html.pop("html", None)
    folder = folder_info(workspace, project)
    return {"name": project.get("name"), "app": (workspace / "studio.json").is_file(), "pages": listing, "page": page,
            "html": html,
            "folder": {key: value for key, value in folder.items() if key not in ("app", "sources", "plan", "start")}}
