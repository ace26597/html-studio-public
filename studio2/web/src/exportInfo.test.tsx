import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { api } from "./api";
import { ExportStartChoice, ExportWays } from "./ExportDialog";
import { exportWays, hasSwitch, type ExportOptions } from "./exportInfo";

const page: ExportOptions = {
  name: "Sales", app: false, pages: ["index.html", "about.html"], page: "index.html",
  html: { available: true, reason: null, bytes: 413_973, inlined: 1, embedded: { files: 4, bytes: 220_932 },
          external: ["cdn.jsdelivr.net"], notes: ["It links to 1 other page of the project (about.html), which are not in the file."] },
  folder: { available: true, reason: null, files: 10, bytes: 348_653, run: null, tools: [], needs: [] },
};
const app: ExportOptions = {
  ...page, app: true,
  html: { ...page.html, available: false, reason: "This project has its own back end.", bytes: 0, inlined: 0,
          embedded: { files: 0, bytes: 0 }, external: [], notes: [] },
  folder: { available: true, reason: null, files: 8, bytes: 21_770, run: "uv run uvicorn server:app --port $PORT",
            tools: ["uv (https://docs.astral.sh/uv/)"], needs: ["the studio's model address (STUDIO_MODEL_URL)"] },
};

describe("export", () => {
  it("says what one file holds and what it still needs", () => {
    const [html, folder, everything] = exportWays(page);
    expect(html.facts).toBe("404 KB · holds 1 style, script or picture and 4 data files (216 KB)");
    expect(html.notes[0]).toBe("Needs the internet for what it still loads from cdn.jsdelivr.net.");
    expect(html.notes[1]).toContain("about.html");
    expect(folder.title).toBe("A folder to host");
    expect(folder.facts).toBe("10 files · 340 KB before zipping");
    expect(folder.notes[0]).toContain("static host");
    expect(everything.what).toContain("not for sharing");
    const alone = exportWays({ ...page, html: { ...page.html, external: [], notes: [] } })[0];
    expect(alone.notes).toEqual(["Needs no internet: nothing is loaded from elsewhere."]);
  });

  it("gives the reason when a way is not available, and what an app needs to run", () => {
    const [html, folder] = exportWays(app);
    expect(html.available).toBe(false);
    expect(html.reason).toContain("back end");
    expect(html.facts).toBe("");
    expect(html.notes).toEqual([]);
    expect(folder.title).toBe("A folder to run");
    expect(folder.notes[0]).toBe("To run it you need uv (https://docs.astral.sh/uv/).");
    expect(folder.notes[1]).toContain("STUDIO_MODEL_URL");
    expect(folder.notes[2]).toContain("starts empty");
  });

  it("draws a download link only for what is available", () => {
    const html = renderToStaticMarkup(<ExportWays ways={exportWays(app)} href={(key) => `/get/${key}`} />);
    expect(html.match(/<a /g)?.length).toBe(2);
    expect(html).not.toContain('href="/get/html"');
    expect(html).toContain('href="/get/folder"');
    expect(html).toContain('href="/get/everything"');
    expect(html).toContain("Not available: This project has its own back end.");
    expect(html.match(/download=""/g)?.length).toBe(2);
  });

  it("says whether an export gets the light and dark switch, and why not", () => {
    const on = { switch: true, pages: 1, reason: null } as const;
    const themed: ExportOptions = { ...page, html: { ...page.html, theme: on }, folder: { ...page.folder, theme: { ...on, pages: 3 } } };
    const [html, folder] = exportWays(themed);
    expect(html.notes.at(-1)).toBe("Has a light and dark switch on the page.");
    expect(folder.notes.at(-1)).toBe("3 pages have a light and dark switch.");
    expect(exportWays({ ...themed, folder: { ...page.folder, theme: on } })[1].notes.at(-1)).toBe("1 page has a light and dark switch.");
    expect(hasSwitch(themed)).toBe(true);
    const none = { switch: false, pages: 0 } as const;
    const plain: ExportOptions = { ...page, html: { ...page.html, theme: { ...none, reason: "one_look" } },
                                   folder: { ...page.folder, theme: { ...none, reason: "own_switch" } } };
    expect(exportWays(plain)[0].notes.at(-1)).toBe("No light and dark switch: the page has one look only.");
    expect(exportWays(plain)[1].notes.at(-1)).toBe("No switch added: a page has a light and dark switch of its own.");
    expect(hasSwitch(plain)).toBe(false);
    // An app's folder is never changed, and an older server says nothing about it: no line either way.
    expect(exportWays({ ...app, folder: { ...app.folder, theme: { ...none, reason: "app" } } })[1].notes.join(" ")).not.toContain("switch");
    expect(exportWays(page).flatMap((way) => way.notes).join(" ")).not.toContain("switch");
    expect(hasSwitch(page)).toBe(false);
    // A way that is not available does not make the choice appear.
    expect(hasSwitch({ ...app, html: { ...app.html, theme: on } })).toBe(false);
  });

  it("asks where the file starts and sends it with both downloads", () => {
    const html = renderToStaticMarkup(<ExportStartChoice start="light" onChange={() => {}} />);
    expect(html).toContain('role="radiogroup"');
    expect(html.match(/role="radio"/g)?.length).toBe(3);
    expect(html).toMatch(/aria-checked="true"[^>]*data-start="light"/);
    expect(html).toContain("The device&#x27;s setting");
    expect(html).toContain("Light on every device, until the reader presses the switch on the page.");
    expect(api.exportPageUrl("p_1")).toBe("/api/projects/p_1/export/page");
    expect(api.exportPageUrl("p_1", "dark")).toBe("/api/projects/p_1/export/page?start=dark");
    expect(api.exportFolderUrl("p_1", "light")).toBe("/api/projects/p_1/export/folder?start=light");
    expect(api.exportFolderUrl("p_1", "auto")).toBe("/api/projects/p_1/export/folder");
  });
});
