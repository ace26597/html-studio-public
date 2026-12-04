// The same run in WebKit (the engine of Safari on an iPad and a phone), with the WebKit already on this Mac.
const { webkit } = require(process.env.PW_CORE);
const fs = require('fs');
const [proxyPort, dataDir, outDir] = process.argv.slice(2);
const STUDIO = 'https://studio.app.test';
const PASS = '__Host-studio2_page';
const failures = [];
const check = (what, ok, detail = '') => { console.log((ok ? '  ok    ' : '  FAIL  ') + what + (!ok && detail ? `   (${detail})` : '')); if (!ok) failures.push(what); };
const PAGE_HTML = `<!doctype html><html><head><meta charset="utf-8"><title>Report</title></head><body>
<h1 id="report">QUARTERLY REPORT</h1><p id="data">loading</p><p id="cookies"></p><p id="kept"></p>
<script>
fetch('data.json').then(r => r.json()).then(d => { document.getElementById('data').textContent = 'data: ' + d.rows; })
  .catch(e => { document.getElementById('data').textContent = 'FETCH FAILED ' + e; });
document.getElementById('cookies').textContent = 'script sees: [' + document.cookie + ']';
try { localStorage.setItem('k', '1'); document.getElementById('kept').textContent = 'storage works'; } catch (e) { document.getElementById('kept').textContent = 'NO STORAGE'; }
</script></body></html>`;

async function pageFrame(page, name, wait = 15000) {
  for (let left = wait; left > 0; left -= 250) {
    for (const frame of page.frames()) {
      if (frame.url().includes(name)) {
        const text = await frame.textContent('body', { timeout: 500 }).catch(() => '');
        if ((text || '').includes('QUARTERLY REPORT')) return frame;
      }
    }
    await page.waitForTimeout(250);
  }
  return null;
}

async function run(width, height) {
  console.log(`\n== webkit at ${width}x${height} ==`);
  const browser = await webkit.launch({ proxy: { server: `http://127.0.0.1:${proxyPort}` } });
  try {
    const device = await browser.newContext({ viewport: { width, height }, ignoreHTTPSErrors: true });
    const page = await device.newPage();
    await page.goto(STUDIO + '/');
    check("not signed in: the studio's address shows the gate", await page.locator('#gate').count() === 1);
    await page.goto(STUDIO + '/__gate/sign-in?email=guest@example.com');
    await page.waitForSelector('#root', { state: 'attached' });
    const made = await page.evaluate(async () => (await fetch('/api/projects', { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Report' }) })).json());
    const name = `p${made.port}-studio.app.test`;
    const folder = `${dataDir}/projects/${made.id}/workspace`;
    fs.writeFileSync(`${folder}/index.html`, PAGE_HTML);
    fs.writeFileSync(`${folder}/data.json`, JSON.stringify({ rows: 42 }));
    const tabWent = [];
    page.on('framenavigated', (frame) => { if (frame === page.mainFrame()) tabWent.push(frame.url()); });
    await page.goto(`${STUDIO}/p/${made.id}`);
    const frame = await pageFrame(page, name);
    check("the page shows in the studio's frame, first time, with no screen", frame !== null, page.frames().map((f) => f.url()).join('; '));
    if (!frame) { await page.screenshot({ path: `${outDir}/webkit-${width}-failed.png` }); return; }
    await frame.waitForFunction("document.getElementById('data').textContent !== 'loading'");
    check('what the page fetches arrives too', await frame.textContent('#data') === 'data: 42', await frame.textContent('#data'));
    check("the page keeps its own storage inside the frame", await frame.textContent('#kept') === 'storage works');
    check('the tab never left the studio', tabWent.every((url) => url.startsWith(STUDIO + '/')), tabWent.join(' '));
    check("the gate's screen was never shown", await page.locator('#gate').count() === 0);
    const passes = (await device.cookies()).filter((c) => c.name === PASS && c.domain === name);
    check('one pass, for the page\'s address only, that scripts cannot read',
      passes.length === 1 && passes[0].httpOnly && passes[0].secure && passes[0].sameSite === 'Lax', JSON.stringify(passes));
    check("the page's own script does not see the pass", !(await frame.textContent('#cookies')).includes('studio2_'));
    await page.screenshot({ path: `${outDir}/webkit-${width}-in-the-studio.png` });
    await page.reload();
    check('opened again, the page loads', (await pageFrame(page, name)) !== null);
    await device.close();

    const other = await browser.newContext({ viewport: { width, height }, ignoreHTTPSErrors: true });
    const visitor = await other.newPage();
    await visitor.goto(`https://${name}/`);
    check("another device, not signed in: the page's address leads to the gate at the studio's address",
      visitor.url().startsWith(STUDIO + '/page-pass') && await visitor.locator('#gate').count() === 1, visitor.url());
    await visitor.goto(STUDIO + '/__gate/sign-in?email=owner@example.com');
    await visitor.goto(`https://${name}/`);
    check('after one sign-in at the studio, the page opens there too', ((await visitor.textContent('body')) || '').includes('QUARTERLY REPORT'));
    await other.close();
  } finally {
    await browser.close();
  }
}

(async () => {
  for (const [w, h] of [[820, 1180], [390, 844], [1440, 900]]) {
    try { await run(w, h); } catch (error) { check(`webkit at ${w} ran`, false, String(error).slice(0, 400)); }
  }
  console.log(failures.length ? '\nFAILED: ' + failures.join('; ') : '\nALL PASSED');
  process.exit(failures.length ? 1 : 0);
})();
