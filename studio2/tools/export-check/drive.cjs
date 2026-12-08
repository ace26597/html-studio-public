// Drives exported pages, opened from files, in a real browser: the light and dark switch
// (CONTRACT.md, "The light and dark switch").
//   PW_CORE=<playwright-core folder> [CHROME_BIN=<a Chromium>] node drive.cjs <chromium|webkit> <out folder> <made.json>
// A forced look is right when the page then looks exactly as it does on a device set that way: every
// element's colours, the picture a <picture> shows, and what the page's own script was told.
const fs = require("fs"), path = require("path"), url = require("url");
const pw = require(process.env.PW_CORE);
const [engine, out, madeFile] = process.argv.slice(2);
const made = JSON.parse(fs.readFileSync(madeFile, "utf8"));
const shots = path.join(out, "shots");
fs.mkdirSync(shots, { recursive: true });
const failures = [];
const check = (what, ok, detail = "") => {
  console.log((ok ? "  ok    " : "  FAIL  ") + what + (!ok && detail ? `   (${detail})` : ""));
  if (!ok) failures.push(what);
};
const file = (...parts) => url.pathToFileURL(path.join(out, ...parts)).href;
const other = (look) => (look === "dark" ? "light" : "dark");

const FINGERPRINT = () => {
  const skip = new Set(["SCRIPT", "STYLE", "LINK", "META", "HEAD", "SOURCE", "TITLE"]);
  const hash = (text) => { let h = 0; for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) | 0; return h; };
  const rows = [];
  for (const el of document.querySelectorAll("*")) {
    if (skip.has(el.tagName) || el.id === "studio-theme-switch") continue;
    const cs = getComputedStyle(el);
    rows.push([el.tagName, cs.color, cs.backgroundColor, cs.borderTopColor, cs.borderTopStyle, cs.fill, cs.stroke, cs.letterSpacing].join("|"));
  }
  const said = document.getElementById("said");
  const named = (src) => (src.indexOf("data:") === 0 ? String(hash(src)) : src.split("/").pop());
  return JSON.stringify({ elements: rows.length, colours: hash(rows.join("\n")), pictures: [...document.images].map((img) => named(img.currentSrc || "")),
    said: said ? said.textContent : null, body: getComputedStyle(document.body).backgroundColor });
};

async function open(browser, device, target, options = {}) {
  const context = await browser.newContext({ colorScheme: device, viewport: options.viewport || { width: 1440, height: 900 },
    javaScriptEnabled: options.js !== false });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (error) => errors.push(String(error.message || error)));
  page.on("console", (message) => { if (message.type() === "error") errors.push(message.text()); });
  await page.goto(target);
  await page.waitForLoadState("load");
  await page.waitForTimeout(300);
  return { context, page, errors };
}
const look = (page) => page.evaluate(FINGERPRINT);
async function native(browser, device, target) {
  const { context, page } = await open(browser, device, target);
  const found = await look(page);
  await context.close();
  return found;
}
const knob = (page) => page.evaluate(() => {
  const host = document.getElementById("studio-theme-switch");
  if (!host) return null;
  const box = host.getBoundingClientRect(), x = box.left + box.width / 2, y = box.top + box.height / 2;
  const button = host.shadowRoot && host.shadowRoot.querySelector("button");
  return { x, y, size: Math.round(box.width) + "x" + Math.round(box.height), onTop: document.elementFromPoint(x, y) === host, spot: host.getAttribute("data-spot"),
    inView: box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight,
    label: button ? button.getAttribute("aria-label") : null, shown: getComputedStyle(host).display };
});
async function press(page) {
  const found = await knob(page);
  await page.mouse.click(found.x, found.y);
  await page.waitForTimeout(250);
  await page.waitForLoadState("load");
  await page.waitForTimeout(350);
}
const kept = (page) => page.evaluate((key) => { try { return localStorage.getItem(key); } catch (e) { return "error"; } }, made.key);
const forced = (page) => page.evaluate(() => document.documentElement.getAttribute("data-studio-theme"));

// A page with two looks: press, compare with a device set the other way, reload, go to its second page, press back.
async function flips(browser, name, target, device, second) {
  const same = await native(browser, device, target), flipped = await native(browser, other(device), target);
  check(`${name}, ${device} device: the two looks differ (the check can tell them apart)`, same !== flipped);
  const { context, page, errors } = await open(browser, device, target);
  const found = await knob(page);
  check(`${name}, ${device} device: the switch is at the top right, 36 px, on top and in view`,
    !!found && found.size === "36x36" && found.onTop && found.inView && found.x > 1300 && found.y < 60, JSON.stringify(found));
  check(`${name}, ${device} device: it offers the other look by name`, !!found && found.label === `Switch to ${other(device)} mode`, found && found.label);
  check(`${name}, ${device} device: before a press the page is as the device shows it`, (await look(page)) === same);
  await press(page);
  check(`${name}, ${device} device: one press gives exactly the ${other(device)} look`, (await look(page)) === flipped,
    `${await look(page)} / wanted ${flipped}`);
  check(`${name}, ${device} device: the root says which look is forced`, (await forced(page)) === other(device));
  check(`${name}, ${device} device: the choice is remembered`, (await kept(page)) === other(device));
  await page.reload();
  await page.waitForLoadState("load");
  await page.waitForTimeout(300);
  check(`${name}, ${device} device: it is still that look after a reload`, (await look(page)) === flipped);
  if (second) {
    const there = await native(browser, other(device), second.target);
    await page.click(second.link);
    await page.waitForLoadState("load");
    await page.waitForTimeout(300);
    check(`${name}, ${device} device: the next page of the folder opens in the chosen look`, (await look(page)) === there,
      `${await look(page)} / wanted ${there}`);
    await page.click(second.back);
    await page.waitForLoadState("load");
    await page.waitForTimeout(300);
  }
  await press(page);
  check(`${name}, ${device} device: a second press is the device's look again`, (await look(page)) === same);
  check(`${name}, ${device} device: and the choice is forgotten`, (await kept(page)) === null && (await forced(page)) === null);
  await page.emulateMedia({ media: "print" });
  check(`${name}, ${device} device: the switch is not printed`, (await knob(page)).shown === "none");
  check(`${name}, ${device} device: no errors on the page`, errors.length === 0, errors.join(" | "));
  await context.close();
}

// A file set to start in one look: that look on a device set the other way, until the switch is pressed.
async function starts(browser, name, target, plain) {
  const dark = await native(browser, "dark", plain), light = await native(browser, "light", plain);
  const { context, page } = await open(browser, "light", target);
  check(`${name}: set to start dark, it is dark on a light device`, (await look(page)) === dark, `${await look(page)} / wanted ${dark}`);
  check(`${name}: nothing is remembered until a press`, (await kept(page)) === null);
  await press(page);
  check(`${name}: a press gives the light look`, (await look(page)) === light);
  check(`${name}: and that choice is remembered`, (await kept(page)) === "light");
  await press(page);
  check(`${name}: a press back to where the file starts forgets the choice`, (await look(page)) === dark && (await kept(page)) === null);
  await context.close();
}

// A page that draws once, or asks once: it is loaded again after a press, so nothing keeps the old colours.
async function redrawn(browser, name, target) {
  const dark = await native(browser, "dark", target);
  const { context, page } = await open(browser, "light", target);
  let loads = 0;
  page.on("load", () => { loads += 1; });
  const before = JSON.parse(await look(page)).said;
  await press(page);
  const after = await look(page);
  check(`${name}: what it drew or asked once is right after a press (${before} → ${JSON.parse(after).said})`,
    after === dark && loads >= 1 && /(#ececf1|dark)$/.test(JSON.parse(after).said || ""), `loads ${loads}, ${after} / wanted ${dark}`);
  await context.close();
}

// A browser is started anew for each group of checks: the WebKit that Playwright ships stops loading
// pages at its 64th browser context, whatever the page is (a blank one too).
const launch = () => (engine === "webkit" ? pw.webkit.launch()
  : pw.chromium.launch(process.env.CHROME_BIN ? { executablePath: process.env.CHROME_BIN } : {}));

async function main() {
  let browser = await launch();
  const fresh = async () => { await browser.close(); browser = await launch(); };
  console.log(`\n${engine} ${browser.version()}`);
  for (const device of ["light", "dark"]) {
    await flips(browser, "one file", file("one", "index.html"), device, null);
    await flips(browser, "folder", file("folder-auto", "index.html"), device,
      { target: file("folder-auto", "pages", "two.html"), link: "#next", back: "#back" });
  }
  await fresh();
  await starts(browser, "one file", file("one", "index-dark.html"), file("one", "index.html"));
  await starts(browser, "folder", file("folder-dark", "index.html"), file("folder-auto", "index.html"));
  for (const way of ["one", "folder-auto"]) {
    await redrawn(browser, `${way}, a canvas drawn once`, file(way, "canvas.html"));
    await redrawn(browser, `${way}, a script that asks once`, file(way, "asks.html"));
    for (const page of ["plain.html", "own.html"]) {
      const { context, page: opened } = await open(browser, "dark", file(way, page));
      check(`${way}, ${page}: no switch is added`, (await knob(opened)) === null);
      await context.close();
    }
  }
  {   // with scripts off the folder's page is as it was: its own stylesheet, the device's look
    const { context, page } = await open(browser, "dark", file("folder-dark", "index.html"), { js: false });
    const body = await page.evaluate(() => getComputedStyle(document.body).backgroundColor).catch((error) => "cannot read: " + error.message);
    check("folder, scripts off: the page still has its stylesheet and the device's look", body === "rgb(17, 19, 24)", body);
    await context.close();
  }
  for (const way of ["one", "folder-auto"]) {   // a page with a link of its own in the top right corner
    const { context, page } = await open(browser, "light", file(way, "header.html"));
    const found = await knob(page);
    const link = await page.evaluate(() => { const a = document.getElementById("last"), b = a.getBoundingClientRect();
      return document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2) === a; });
    check(`${way}, a page with its own link at the top right: the switch takes a free corner and the link stays in reach`,
      !!found && found.spot === "bottom-right" && found.onTop && found.inView && link, JSON.stringify({ found, link }));
    await context.close();
  }
  await fresh();
  for (const way of ["one", "folder-auto"]) {
    {   // the switch is beside the page's body, not in it: the page's own rules and scripts do not meet it
      const { context, page } = await open(browser, "light", file(way, "lastchild.html"));
      const found = await page.evaluate(() => { const foot = document.getElementById("foot");
        return { back: getComputedStyle(foot).backgroundColor, last: document.body.lastElementChild.tagName, children: foot.dataset.children,
          beside: document.getElementById("studio-theme-switch").parentNode === document.documentElement }; });
      check(`${way}, a page that styles its last child: it is still the last child, and still styled`,
        found.back === "rgb(255, 0, 0)" && found.last === "FOOTER" && found.children === "3" && found.beside, JSON.stringify(found));
      await context.close();
    }
    for (const name of ["bodyscheme.html", "imports.html"]) {   // two looks declared on the body; a stylesheet imported in a <style>
      const dark = await native(browser, "dark", file(way, name)), light = await native(browser, "light", file(way, name));
      const { context, page } = await open(browser, "light", file(way, name));
      await press(page);
      const after = await look(page);
      check(`${way}, ${name}: one press gives exactly the dark look`, light !== dark && after === dark, `${after} / wanted ${dark}`);
      await context.close();
    }
    {   // the reader typed something: a press never reloads the page; "Reload" is offered and does it when asked
      const dark = await native(browser, "dark", file(way, "typed.html"));
      const { context, page } = await open(browser, "light", file(way, "typed.html"));
      let loads = 0;
      page.on("load", () => { loads += 1; });
      await page.fill("#field", "my words");
      await press(page);
      const offer = () => page.evaluate(() => { const pill = document.getElementById("studio-theme-switch").shadowRoot.querySelectorAll("button")[1];
        const box = pill.getBoundingClientRect(); return { shown: getComputedStyle(pill).display !== "none", text: pill.textContent, x: box.left + box.width / 2, y: box.top + box.height / 2 }; });
      const offered = await offer();
      const kept = await page.inputValue("#field");
      check(`${way}, a page the reader typed into: a press does not reload it, the words stay, and Reload is offered`,
        loads === 0 && kept === "my words" && offered.shown && offered.text === "Reload" && (await forced(page)) === "dark", JSON.stringify({ loads, kept, offered }));
      await page.mouse.click(offered.x, offered.y);
      await page.waitForLoadState("load");
      await page.waitForTimeout(350);
      check(`${way}, a page the reader typed into: Reload loads it again in the chosen look`, loads >= 1 && (await look(page)) === dark, `loads ${loads}`);
      check(`${way}, a page the reader typed into: after that nothing more is offered`, !(await offer()).shown);
      await context.close();
    }
  }
  {   // a page of the export shown inside another: one button, and the inner page follows it
    const { context, page } = await open(browser, "light", file("folder-auto", "outer.html"));
    await page.waitForTimeout(400);
    const inner = page.frames().find((frame) => frame.url().includes("asks.html"));
    const before = await inner.evaluate(() => ({ button: !!document.getElementById("studio-theme-switch"), back: getComputedStyle(document.body).backgroundColor }));
    await press(page);
    await page.waitForTimeout(500);
    const again = page.frames().find((frame) => frame.url().includes("asks.html"));
    const after = await again.evaluate(() => ({ button: !!document.getElementById("studio-theme-switch"), back: getComputedStyle(document.body).backgroundColor,
      said: document.getElementById("said").textContent }));
    check("folder, a page shown inside another: the inner page has no button of its own and takes the look chosen outside",
      !before.button && before.back === "rgb(255, 255, 255)" && !after.button && after.back === "rgb(16, 16, 16)" && after.said === "asked once: dark",
      JSON.stringify({ before, after }));
    await context.close();
  }
  {   // a phone
    const { context, page } = await open(browser, "light", file("one", "index.html"), { viewport: { width: 390, height: 800 } });
    const found = await knob(page);
    check("at 390 wide the switch is on top and in view", !!found && found.onTop && found.inView, JSON.stringify(found));
    await context.close();
  }
  for (const [index, real] of made.real.entries()) {   // real projects: the same comparison, and pictures to look at
    await fresh();
    for (const [way, target] of [["one", real.one], ["folder", real.folder]]) {
      if (!target) continue;
      for (const device of ["light", "dark"]) {
        const name = `real ${index + 1}, ${way}, ${device} device`;
        const flipped = await native(browser, other(device), file(target));
        const { context, page } = await open(browser, device, file(target));
        const found = await knob(page);
        if (!real.theme.switch) { check(`${name}: no switch (${real.theme.reason})`, found === null); await context.close(); continue; }
        check(`${name}: the switch is there, on top and in view`, !!found && found.onTop && found.inView, JSON.stringify(found));
        await page.screenshot({ path: path.join(shots, `${engine}-real${index + 1}-${way}-${device}-1-as-opened.png`) });
        await press(page);
        check(`${name}: one press gives exactly the ${other(device)} look`, (await look(page)) === flipped, `${await look(page)} / wanted ${flipped}`);
        await page.screenshot({ path: path.join(shots, `${engine}-real${index + 1}-${way}-${device}-2-after-a-press.png`) });
        await context.close();
      }
    }
  }
  await browser.close();
  console.log(failures.length ? `\n${engine}: ${failures.length} FAILED` : `\n${engine}: all passed`);
  process.exit(failures.length ? 1 : 0);
}
main().catch((error) => { console.error("FAILED TO RUN:", error.message.split("\n").slice(0, 4).join(" | ")); process.exit(2); });
