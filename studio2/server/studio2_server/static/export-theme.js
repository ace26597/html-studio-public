/* Studio export: the light and dark switch (CONTRACT.md, "The light and dark switch").
   START is where this file starts: "auto" (the device's setting), "light" or "dark". KEY is where
   the person's choice is remembered on this device. */
(function () {
  "use strict";
  var START = __START__, KEY = __KEY__;
  if (window.__studioTheme) return;
  var root = document.documentElement;
  var real = typeof window.matchMedia === "function" ? window.matchMedia.bind(window) : null;
  var NAMES = /prefers-color-scheme/i;
  var base = START === "light" || START === "dark" ? START : null;   // the look the file starts in; null: the device's
  var mode = base;                                                    // the look forced now; null: the device's
  var forced = false;                                                 // whether any rule was ever changed

  // One condition is replaced and the rest of the query kept: true for the look that is on, false for the other.
  function force(query, to) {
    if (!to) return query;
    return String(query).replace(/\(\s*prefers-color-scheme\s*:\s*(dark|light)\s*\)/gi, function (whole, which) {
      return which.toLowerCase() === to ? "(min-width:0px)" : "(max-width:0px)";
    });
  }
  function device() { return real && real("(prefers-color-scheme: dark)").matches ? "dark" : "light"; }
  function look() { return mode || device(); }
  function stored() {
    try { var value = window.localStorage.getItem(KEY); return value === "light" || value === "dark" ? value : null; }
    catch (e) { return null; }
  }
  function keep(value) {
    try { if (value) window.localStorage.setItem(KEY, value); else window.localStorage.removeItem(KEY); } catch (e) {}
  }
  mode = stored() || base;

  // -- the rules of the style sheets this page can read ---------------------------------------------
  var seen = typeof WeakMap === "function" ? new WeakMap() : null;     // rule → {text: its own condition, on: the look applied}
  var declared = typeof WeakMap === "function" ? new WeakMap() : null; // rule → its own color-scheme, when it names both looks
  function rules(list) {
    for (var i = 0; i < list.length; i++) {
      var rule = list[i], media = null, inner = null, style = null;
      try { media = rule.media; } catch (e) {}
      try { style = rule.style || null; } catch (e) {}
      if (style && declared) {      // `color-scheme: light dark` on any element follows the device: with a look forced, it is that one
        var had = declared.get(rule);
        if (!had) {
          var value = style.getPropertyValue("color-scheme");
          if (value && both(value)) { had = { value: value, priority: style.getPropertyPriority("color-scheme"), on: null }; declared.set(rule, had); }
        }
        if (had && had.on !== mode) {
          try { style.setProperty("color-scheme", mode || had.value, had.priority); had.on = mode; } catch (e) {}
        }
      }
      if (media && seen && typeof media.mediaText === "string") {
        var known = seen.get(rule);
        if (!known && NAMES.test(media.mediaText)) { known = { text: media.mediaText, on: null }; seen.set(rule, known); }
        if (known && known.on !== mode) {
          try { media.mediaText = force(known.text, mode); known.on = mode; } catch (e) {}
        }
      }
      try { inner = rule.cssRules || (rule.styleSheet && rule.styleSheet.cssRules); } catch (e) {}
      if (inner && inner.length) rules(inner);
    }
  }
  function sheets() {
    if (!mode && !forced) return;           // following the device and nothing was changed: nothing to do
    forced = true;
    var all = [].slice.call(document.styleSheets || []).concat([].slice.call(document.adoptedStyleSheets || []));
    for (var i = 0; i < all.length; i++) {
      var owner = all[i].ownerNode;
      if (owner && owner.getAttribute && owner.getAttribute("data-studio-scheme")) continue;   // a prepared copy: switched whole
      try { rules(all[i].cssRules); } catch (e) {}      // another site's sheet, or a file's sheet for a page opened from a file
    }
  }

  // -- media attributes: the prepared copies of a stylesheet, and pictures, links and styles that name the setting ---
  function elements() {
    var i, el, want, own;
    // A link whose media is already right is never touched: Chrome stops holding scripts back for a
    // stylesheet whose media attribute is set after the page has begun to load.
    var copies = document.querySelectorAll("link[data-studio-scheme],style[data-studio-scheme]");
    for (i = 0; i < copies.length; i++) {
      el = copies[i];
      want = el.getAttribute("data-studio-scheme") === (mode || "auto") ? (el.getAttribute("data-studio-media") || "all") : "not all";
      if ((el.getAttribute("media") || "all") !== want) el.setAttribute("media", want);
    }
    var others = document.querySelectorAll("source[media],link[media],style[media],meta[media]");
    for (i = 0; i < others.length; i++) {
      el = others[i];
      if (el.hasAttribute("data-studio-scheme")) continue;
      own = el.getAttribute("data-studio-media");
      if (own === null) {
        own = el.getAttribute("media") || "";
        if (!NAMES.test(own)) continue;
        el.setAttribute("data-studio-media", own);
      }
      want = force(own, mode);
      if (el.getAttribute("media") !== want) el.setAttribute("media", want);
    }
  }

  // -- color-scheme: form controls, scroll bars and light-dark() follow when the page uses both -------
  function both(text) { return /light/i.test(text) && /dark/i.test(text); }
  function scheme() {
    var style = document.getElementById("studio-theme-scheme");
    if (style) style.textContent = "";
    var meta = document.querySelector('meta[name="color-scheme"]'), asks = "";
    if (meta) {
      asks = meta.getAttribute("data-studio-content");
      if (asks === null) { asks = meta.getAttribute("content") || ""; meta.setAttribute("data-studio-content", asks); }
      if (meta.getAttribute("content") !== asks) meta.setAttribute("content", asks);
    }
    if (!mode) return;
    var used = "";
    try { used = window.getComputedStyle(root).colorScheme || ""; } catch (e) {}
    if (!both(used) && !both(asks)) return;
    if (meta && both(asks)) meta.setAttribute("content", mode);
    if (!style) {
      style = document.createElement("style");
      style.id = "studio-theme-scheme";
      (document.head || root).appendChild(style);
    }
    style.textContent = ":root{color-scheme:" + mode + " !important}";
  }

  // -- scripts that ask: matchMedia answers for the look that is on -----------------------------------
  var asked = {};
  if (real) {
    window.matchMedia = function (query) {
      var text = String(query);
      if (!NAMES.test(text)) return real(text);
      if (Object.prototype.hasOwnProperty.call(asked, text)) return asked[text];
      var listeners = [];
      var list = {
        media: text, onchange: null,
        addEventListener: function (type, fn, options) {
          if (type !== "change" || !fn || listeners.some(function (one) { return one.fn === fn; })) return;
          listeners.push({ fn: fn, once: !!(options && options.once) });
        },
        removeEventListener: function (type, fn) {
          if (type === "change") listeners = listeners.filter(function (one) { return one.fn !== fn; });
        },
        addListener: function (fn) { list.addEventListener("change", fn); },
        removeListener: function (fn) { list.removeEventListener("change", fn); },
        dispatchEvent: function () { return true; }
      };
      Object.defineProperty(list, "matches", { enumerable: true, get: function () { return real(force(text, mode)).matches; } });
      var was = list.matches;
      list.__heard = function () { return listeners.length > 0 || typeof list.onchange === "function"; };
      list.__check = function () {
        var now = list.matches;
        if (now === was) return;
        was = now;
        var event = { type: "change", matches: now, media: text, target: list, currentTarget: list };
        var call = listeners.map(function (one) { return one.fn; }).concat(typeof list.onchange === "function" ? [list.onchange] : []);
        listeners = listeners.filter(function (one) { return !one.once; });
        call.forEach(function (fn) {
          try { if (typeof fn === "function") fn.call(list, event); else if (fn && fn.handleEvent) fn.handleEvent(event); }
          catch (e) { setTimeout(function () { throw e; }, 0); }
        });
      };
      try {       // the device changing while this page follows it
        var live = real(text);
        if (live.addEventListener) live.addEventListener("change", list.__check); else if (live.addListener) live.addListener(list.__check);
      } catch (e) {}
      asked[text] = list;
      return list;
    };
  }
  function answers() { for (var text in asked) asked[text].__check(); }
  // Something drawn once would keep the old colours: a page that asked and does not listen, or draws on a canvas.
  function redraw() {
    var any = false;
    for (var text in asked) { any = true; if (asked[text].__heard()) return false; }
    return any || !!document.querySelector("canvas");
  }

  // -- the button --------------------------------------------------------------------------------------
  var SUN = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">' +
    '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  var MOON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/></svg>';
  var LIGHT = "background:rgba(255,255,255,.88);color:#1d1d22;border:1px solid rgba(0,0,0,.2)";
  var DARK = "background:rgba(30,31,36,.88);color:#f2f2f2;border:1px solid rgba(255,255,255,.28)";
  var KNOB = "all:initial;box-sizing:border-box;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;" +
    "justify-content:center;cursor:pointer;box-shadow:0 1px 5px rgba(0,0,0,.22);-webkit-tap-highlight-color:transparent;";
  var PILL = "all:initial;box-sizing:border-box;height:28px;padding:0 11px;border-radius:14px;align-items:center;cursor:pointer;" +
    "font:600 12px/1 system-ui,-apple-system,'Segoe UI',sans-serif;box-shadow:0 1px 5px rgba(0,0,0,.22);-webkit-tap-highlight-color:transparent;";
  var host = null, knob = null, pill = null, row = null, offered = false;
  var inner = false;        // inside a page of the same export that has the switch: no second button here
  function button() {
    if (host || inner) return;
    host = document.createElement("div");
    host.id = "studio-theme-switch";
    host.setAttribute("style", "all:initial;position:fixed;z-index:2147483000;display:block");
    var inside = host.attachShadow ? host.attachShadow({ mode: "open" }) : host;
    if (inside !== host) {
      var style = document.createElement("style");
      style.textContent = "button{opacity:.82;transition:opacity .15s}button:hover,button:focus-visible{opacity:1}" +
        "button:focus-visible{outline:2px solid #4c8dff;outline-offset:2px}svg{width:18px;height:18px;display:block}" +
        "@media print{:host{display:none!important}}";
      inside.appendChild(style);
    }
    row = document.createElement("div");
    knob = document.createElement("button");
    knob.type = "button";
    knob.addEventListener("click", function () { choose(look() === "dark" ? "light" : "dark"); });
    pill = document.createElement("button");
    pill.type = "button";
    pill.textContent = "Reload";
    pill.setAttribute("title", "Load the page again, so what it drew earlier takes this look");
    pill.setAttribute("aria-label", "Reload the page so everything takes this look");
    pill.addEventListener("click", function () { try { window.location.reload(); } catch (e) {} });
    row.appendChild(knob);
    row.appendChild(pill);
    inside.appendChild(row);
    put(SPOTS[0]);
    // Next to the page's body, not in it: the page's own rules and scripts (`body > :last-child`, the
    // number of its children, a script that writes the body anew) never meet it.
    root.appendChild(host);
    paint();
    place();
  }

  // Where it sits: the top right, unless a link, a control or text of the page is already there; then the
  // first free corner. Looked at when the page has loaded and when the window changes size, never while
  // the page scrolls (it would jump about).
  var SPOTS = [["top", "right"], ["bottom", "right"], ["bottom", "left"], ["top", "left"]];
  var BUSY = "a,button,input,select,textarea,summary,label,[role=button],[role=link],[role=tab],[contenteditable],[onclick]";
  function put(spot) {
    ["top", "right", "bottom", "left"].forEach(function (side) {
      var on = side === spot[0] || side === spot[1];
      host.style[side] = on ? "10px" : "auto";
      if (on) host.style[side] = "max(10px,env(safe-area-inset-" + side + "))";      // kept only where the browser knows it
    });
    host.setAttribute("data-spot", spot.join("-"));
    if (row) row.setAttribute("style", "all:initial;display:flex;align-items:center;gap:6px;flex-direction:" + (spot[1] === "right" ? "row-reverse" : "row"));
  }
  function box(spot) {
    var wide = root.clientWidth || window.innerWidth, high = root.clientHeight || window.innerHeight;
    var x = spot[1] === "right" ? wide - 46 : 10, y = spot[0] === "bottom" ? high - 46 : 10;
    return { left: x, top: y, right: x + 36, bottom: y + 36 };
  }
  function taken(spot) {
    if (!document.elementsFromPoint) return false;
    var at = box(spot);
    for (var x = at.left + 3; x <= at.right - 3; x += 15) {
      for (var y = at.top + 3; y <= at.bottom - 3; y += 15) {
        var stack = document.elementsFromPoint(x, y), top = stack[0] === host ? stack[1] : stack[0];
        if (!top || top === root || top === document.body) continue;
        if (top.closest && top.closest(BUSY)) return true;
        for (var node = top.firstChild; node; node = node.nextSibling) {      // its own words, where they really are
          if (node.nodeType !== 3 || !/\S/.test(node.nodeValue)) continue;
          var range = document.createRange();
          range.selectNodeContents(node);
          var boxes = range.getClientRects();
          for (var i = 0; i < boxes.length; i++) {
            if (boxes[i].left < at.right && boxes[i].right > at.left && boxes[i].top < at.bottom && boxes[i].bottom > at.top) return true;
          }
        }
      }
    }
    return false;
  }
  function place() {
    if (host && host.isConnected === false) { host = knob = pill = row = null; button(); return; }   // the page replaced its root
    if (!host) return;
    var spot = SPOTS[0];
    for (var i = 0; i < SPOTS.length; i++) { if (!taken(SPOTS[i])) { spot = SPOTS[i]; break; } }
    put(spot);
  }
  function paint() {
    if (!knob) return;
    var now = look(), label = now === "dark" ? "Switch to light mode" : "Switch to dark mode";
    knob.setAttribute("style", KNOB + (now === "dark" ? DARK : LIGHT));
    knob.setAttribute("data-look", now);
    knob.setAttribute("aria-label", label);
    knob.setAttribute("title", label);
    knob.innerHTML = now === "dark" ? SUN : MOON;
    var icon = knob.firstChild;
    if (icon && icon.setAttribute) { icon.setAttribute("width", "18"); icon.setAttribute("height", "18"); }
    if (pill) pill.setAttribute("style", PILL + (now === "dark" ? DARK : LIGHT) + ";display:" + (offered ? "inline-flex" : "none"));
  }

  // The prepared copies of a stylesheet (a folder's page; see folder_theme in export.py). Called by a
  // script that sits right after the stylesheet's link, as the page is read: the two copies are written
  // into the page there, with only the right one on. Written in, they hold scripts back until they have
  // loaded, as the stylesheet itself does, so a script that draws once at load sees the look that is on.
  function quoted(text) { return String(text).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/[<]/g, "&lt;"); }
  function copies(script) {
    if (!script || document.readyState !== "loading") return;
    var link = script.previousElementSibling, on = mode || "auto", html = "";
    ["light", "dark"].forEach(function (which) {
      var href = script.getAttribute("data-" + which), own = script.getAttribute("data-media-" + which);
      if (!href) return;
      html += '<link rel="stylesheet" href="' + quoted(href) + '" media="' + quoted(which === on ? (own || "all") : "not all") +
        '" data-studio-scheme="' + which + '"' + (own !== null ? ' data-studio-media="' + quoted(own) + '"' : "") + ">";
    });
    if (on !== "auto" && link && link.getAttribute("data-studio-scheme") === "auto") link.setAttribute("media", "not all");
    document.write(html);
  }

  function apply() {
    if (mode) root.setAttribute("data-studio-theme", mode); else root.removeAttribute("data-studio-theme");
    sheets(); elements(); scheme(); paint();
  }
  // What the reader did in the page since it loaded: a click, a key, something typed. A reload would lose it.
  var touched = false;
  ["pointerdown", "keydown", "input", "change"].forEach(function (type) {
    window.addEventListener(type, function (event) {
      if (type === "keydown" && /^(Tab|Shift|Control|Alt|Meta|CapsLock)$/.test(event.key || "")) return;
      if (host && event.composedPath && event.composedPath().indexOf(host) >= 0) return;
      touched = true;
    }, true);
  });
  // After a change of look: a page that drew once is loaded again, but only when the reader has done
  // nothing in it yet and the choice is remembered (the page would come back in the other look
  // otherwise). In every other case the reader is offered "Reload" beside the switch, and nothing is lost.
  function settle() {
    var stale = redraw(), lasting = (stored() || base) === mode;
    if (stale && lasting && !touched) { try { window.location.reload(); return; } catch (e) {} }
    offered = stale && lasting;
    paint();
  }
  function choose(next) {
    if (next !== "light" && next !== "dark") next = null;
    mode = next === null || next === (base || device()) ? base : next;      // back where the file starts: forget the choice
    keep(mode === base ? null : mode);
    apply(); answers();
    askers.forEach(function (inside) {                      // pages of this export shown inside this one: only those that asked
      try { inside.postMessage({ studioThemeKey: KEY, studioTheme: "set", mode: mode }, "*"); } catch (e) {}
    });
    settle();
  }
  // A choice made elsewhere: in another tab of the same report, or in the page this one is shown inside.
  function told(next) {
    next = next === "light" || next === "dark" ? next : base;
    if (next === mode) return;
    mode = next;
    apply(); answers(); settle();
  }
  window.addEventListener("storage", function (event) { if (event.key === KEY || event.key === null) told(stored()); });
  var framed = false, askers = [];
  try { framed = window.parent !== window; } catch (e) { framed = true; }
  window.addEventListener("message", function (event) {
    var data = event.data;
    if (!data || typeof data !== "object" || data.studioThemeKey !== KEY) return;
    if (data.studioTheme === "ask" && event.source && event.source !== window) {
      if (askers.indexOf(event.source) < 0) askers.push(event.source);
      try { event.source.postMessage({ studioThemeKey: KEY, studioTheme: "have", mode: mode }, "*"); } catch (e) {}
    } else if (framed && event.source === window.parent && (data.studioTheme === "have" || data.studioTheme === "set")) {
      inner = true;       // the page around this one has the switch: one button, and this page follows it
      if (host && host.parentNode) host.parentNode.removeChild(host);
      host = knob = pill = row = null;
      told(data.mode);
    }
  });
  if (framed) { try { window.parent.postMessage({ studioThemeKey: KEY, studioTheme: "ask" }, "*"); } catch (e) {} }

  // Styles arrive after this script (it is first in the head): each one is seen as it is added.
  function ours(node) { return !!(node && node.id && String(node.id).indexOf("studio-theme") === 0); }
  function matters(node) {
    if (!node || node.nodeType !== 1 || ours(node)) return false;
    var name = node.nodeName;
    if (name === "STYLE" || name === "LINK" || name === "SOURCE" || name === "META") return true;
    return !!(node.firstElementChild && node.querySelector && node.querySelector("style,link,source"));
  }
  if (typeof MutationObserver === "function") {
    new MutationObserver(function (records) {
      for (var i = 0; i < records.length; i++) {
        var record = records[i], hit = record.target && record.target.nodeName === "STYLE" && !ours(record.target);
        for (var j = 0; !hit && j < record.addedNodes.length; j++) {
          var node = record.addedNodes[j];
          if (!matters(node)) continue;
          hit = true;
          if (node.nodeName === "LINK") node.addEventListener("load", apply);
        }
        if (hit) { apply(); return; }
      }
    }).observe(root, { childList: true, subtree: true });
  }
  function ready() { button(); apply(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready();
  window.addEventListener("load", function () { apply(); place(); setTimeout(place, 1500); });
  var resized = 0;
  window.addEventListener("resize", function () { clearTimeout(resized); resized = setTimeout(place, 200); });
  try {
    var dark = real && real("(prefers-color-scheme: dark)");
    if (dark && dark.addEventListener) dark.addEventListener("change", paint); else if (dark && dark.addListener) dark.addListener(paint);
  } catch (e) {}
  apply();
  window.__studioTheme = { look: look, choose: choose, copies: copies, forced: function () { return mode; } };
})();
