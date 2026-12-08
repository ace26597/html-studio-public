<div align="center">

# HTML Studio

**Describe a page. A real coding agent builds it in a folder you own, while you watch.**

[How it works](https://ace26597.github.io/html-studio-public/) &nbsp;·&nbsp;
[Benchmarks](https://ace26597.github.io/html-studio-public/benchmarks/) &nbsp;·&nbsp;
[Quick start](#quick-start) &nbsp;·&nbsp;
[Examples](#examples) &nbsp;·&nbsp;
[Safety](#safety)

[![One request from a blank page to a finished data explorer, then a change made by pointing at the page](studio2/docs/demo/studio-demo.gif)](studio2/docs/demo/studio-demo.mp4)

</div>

*One real run, 95 seconds of video: 52 minutes of agent work as a time-lapse, then a change made
by selecting a heading and asking (34 seconds). The clock shows real time. Recorded 12 November
2026. [Full-size video](studio2/docs/demo/studio-demo.mp4) · [how it was recorded](studio2/tools/demo-video/README.md)*

A page per project, with a chat connected to a real coding agent. You say what you want; the
agent works in the project's folder with files, a shell, the web, skills and connectors, and
the page changes while it works. It starts from a blank page, or from an app you already have
on the same computer.

It runs on your own machine. It is a personal project at an early stage: read
[Safety](#safety) and [What it cannot do yet](#what-it-cannot-do-yet) before you rely on it.

## Quick start

You need macOS or Linux (x86-64 or ARM64), `git`, `bash` and `curl` or `wget`. Windows is not
supported.

```sh
git clone https://github.com/ace26597/html-studio-public.git html-studio
./html-studio/studio2/install.sh
```

The installer fetches what is missing (`uv`, Python 3.12 and the server's packages at tested
versions, and Node when the one here is too old for the build), builds the interface and writes a `studio` command into `~/.local/bin`. It does not use sudo and is safe to
run again. It asks up to four questions; `--yes` asks nothing.

On first run, `studio setup` asks three things (also asked on screen if you skip it):

1. **Which model account** (see below).
2. **Where it runs:** this computer only (the default), or also a private network address,
   port 8200 unless you change it.
3. **Who uses it:** just you, or shared. Shared switches the Claude plan off for the people you
   share with.

Then `studio start` prints the address, normally `http://127.0.0.1:8200/`, and opens the browser.
Press **New page** and type what you want. When something does not work, run `studio doctor`.

Tested on macOS, and installed and running on Red Hat Enterprise Linux (the owner's report, 13 November 2026). Debian and Ubuntu have not been run.
Full detail, every command and what was tested: [install and first run](studio2/docs/install.md).

## Model accounts

Claude models work best; other models are experimental, and the [benchmarks](https://ace26597.github.io/html-studio-public/benchmarks/) show which ones worked.

| Account | What has actually been run |
|---|---|
| Your Claude plan, signed in on this computer | Almost every recorded run, on Opus, Sonnet and Haiku. For your own requests only: on a shared studio, guests never run on it |
| An Anthropic API key | Environment tested; no paid request made |
| Claude on Amazon Bedrock, Google Vertex AI or Microsoft Foundry | Environment tested; no paid request made |
| A gateway you run that speaks Anthropic's format, such as LiteLLM | Whole requests on 26 models of twelve providers through LiteLLM and OpenRouter; [what each did](studio2/docs/model-comparison.md) |
| A key from OpenAI, OpenRouter, Azure OpenAI or Gemini | One GPT model through a stand-in gateway; no real key of these providers used |

Keys go in the system keychain (or a file only you can read, on a machine without one), never in
the config file. Full text, setup commands and what to
expect on non-Claude models: [model accounts](studio2/docs/models.md).

## Why it is different

| | | |
|---|---|---|
| **A real agent, not a template**<br>It works in the project's folder with files, a shell, the web and a browser of its own, and can start helpers for the parts of a large job. | **You stay in the page**<br>Select a part and say what to change, retype text where it stands, or draw what you want on the page. | **It checks its own work**<br>It looks at its page in a real browser, and **Verify content** compares the figures on it with the sources it saved. |
| **Yours to keep**<br>Every project is a folder with its own version history. Export gives one HTML file that opens from a double click. | **Your choice of model**<br>Your Claude plan, or any model through a gateway. The same job was [given to 28 of them](https://ace26597.github.io/html-studio-public/benchmarks/). | **The cost, every time**<br>Each request shows what it cost, and says whether the provider reported the figure or the studio worked it out. |

[![A project in the studio: a finished sales dashboard, with the chat panel showing the agent's closing notes, a saved version, the time and cost of the request, and suggested next steps](docs/assets/studio-project.jpg)](https://ace26597.github.io/html-studio-public/)

*A request as it ended: the page the agent built, its notes, the version it saved, what it took
(4 minutes 15 seconds, about $2.74 at API prices on a Claude plan) and what to ask next.
[How a request gets here](https://ace26597.github.io/html-studio-public/).*

## How it works, and what was measured

[![Eight dashboards, each built by a different model from the same request](docs/benchmarks/model-comparison/banner.jpg)](https://ace26597.github.io/html-studio-public/benchmarks/)

**[How it works](https://ace26597.github.io/html-studio-public/)** is a short guide: what happens to a
request, what the parts are, how the studio checks its own work, and what it is not.

**[Benchmarks](https://ace26597.github.io/html-studio-public/benchmarks/)** has what was run and
what it showed. On 19 November 2026 the same request and the same data file went to 28 models, from
Claude, GPT and Gemini to DeepSeek, Kimi and GLM, each in a new project, and every page was opened in
a real browser and checked against the data's true numbers: 19 passed all eleven checks, at costs
from 4 cents to 2 dollars. Also there: a simpler request on 12 models, and the cost the studio
shows checked against the provider's own figures. The same comparison as a page on GitHub, with a
picture of every dashboard: [one job, the same for every model](studio2/docs/model-comparison.md).

Both pages are in the studio too: **How it works** and **Benchmarks** sit in the top bar of the
projects page, served by the studio itself, so they open without the internet.

## What you can do

Cut from real recordings of the real interface.

| | |
|---|---|
| **Ask, and watch it work**<br>[![A request is typed and the agent researches and writes the page](studio2/docs/demo/clips/ask-report.gif)](studio2/docs/demo/clips/ask-report.mp4)<br>Type a request; the page changes while the agent works. | **Edit text in place**<br>[![A heading is clicked and retyped, and saved as a version](studio2/docs/demo/clips/edit-text.gif)](studio2/docs/demo/clips/edit-text.mp4)<br>Retype text on the page directly. |
| **Point at a part and ask**<br>[![A checklist is selected and turned into tick boxes](studio2/docs/demo/clips/select-ask.gif)](studio2/docs/demo/clips/select-ask.mp4)<br>Select one part and say what to change. | **Draw on the page**<br>[![A box, a circle and a note are drawn on the page and built by the agent](studio2/docs/demo/clips/draw.gif)](studio2/docs/demo/clips/draw.mp4)<br>Circle, box, note or drag things, then send the drawing. |
| **An app with its own back end**<br>[![A request becomes a running app, which is then used](studio2/docs/demo/clips/app.gif)](studio2/docs/demo/clips/app.mp4)<br>The studio starts the app's server and shows its log. | **Files and versions**<br>[![The project's files and its list of versions](studio2/docs/demo/clips/versions-files.gif)](studio2/docs/demo/clips/versions-files.mp4)<br>Every request and edit is a version you can restore. |
| **Choose how much to do**<br>[![Quick is chosen under the chat box and a short comparison page comes back](studio2/docs/demo/clips/depth.gif)](studio2/docs/demo/clips/depth.mp4)<br>Quick, Standard or Deep, set per request; this Quick one took 3 minutes 15 seconds. | **Check the page**<br>[![Check this page is pressed on an app and a result card lists what was checked and fixed](studio2/docs/demo/clips/check.gif)](studio2/docs/demo/clips/check.mp4)<br>A separate checker goes over the page and reports counts and findings in a card. The button is now called **Verify content**; the recording shows its earlier name. |

## What it makes

| Ask for | What comes back |
|---|---|
| **A report on a question** | A sourced page. The agent saves every page and PDF it reads, and a check compares the marked figures with them |
| **A dashboard** | Charts and tables from files you drop in (CSV, Parquet, JSON) or your own database, read-only |
| **An app** | A page with a back end of its own, started and watched by the studio on the project's address |
| **A deck, a document, a workbook** | PowerPoint, Word and Excel files, and PDF and other formats when asked |
| **Diagrams, animation, video** | Diagrams drawn and checked by the studio; animation, 3D and pictures rendered to MP4, GIF or WebM |
| **A change to an app you have** | A safe copy of its folder to work on, sent back with **Make it live** after your Allow |
| **A better-looking page** | **Polish the look** fixes clear defects at desktop, tablet and phone width, and adds no content |
| **A skill of your own** | Describe a job, and the agent writes a skill for it; you approve the whole text before it is saved |

<details>
<summary><b>Each of these in full, with what it needs</b></summary>

- **Sourced reports.** The agent saves every page or PDF it reads, and a check compares marked
  figures with the saved source.
- **Dashboards and data analysis** from files you drop in (CSV, Parquet, JSON) or your own
  PostgreSQL, Redshift or MySQL database, read-only.
- **Apps with their own back end**, served on the project's address. An app keeps what it writes
  while it runs in `state/`, which is not versioned and does not reload the page. A Python app's
  packages are pinned in a lock file, so it runs on the same versions every time. An app you stop
  stays stopped when the studio restarts.
- **PowerPoint, Word and Excel files** (needs LibreOffice), handed over in other formats when
  asked (PDF, RTF, ODT, EPUB, CSV; Markdown ones need pandoc). **Very large ones** (a 100-slide
  deck, a 50-sheet workbook) are built from a plan, a ledger of every figure and one helper for
  the look, section by section, then checked and reviewed in batches. **Diagrams** drawn by the
  studio and checked before they are shown. **Animation, 3D, pictures and video** rendered to
  MP4, GIF or WebM (needs `ffmpeg`).
- **Checked figures, in files too.** **Verify content** compares the figures on the page, and in
  the decks, documents, workbooks and PDFs made with it, against the saved sources and data, and
  names the slide, paragraph or cell that does not agree.
- **Apps behind a sign-in.** When you are signed in to a project's app in your browser, the
  agent can see the app as you do (your choice per project, kept in memory only).
- **Skills of your own.** Describe a job in your own words, or point at a report or app you
  like, and the agent writes a skill for it. You approve the whole text before it is saved, and
  every skill exports as a file to share.
- **A finished look.** **Polish the look** has the agent see the page at desktop width first, then tablet and phone,
  in pieces large enough to judge, with what the studio measured in the browser (text cut off,
  sideways scrolling, overlaps, faint or tiny text, missing padding). It fixes clear defects and
  suggests the rest; it adds no content.
- **Generated media** from Higgsfield. Every request shows its price and waits for your Allow.
- **Your own app.** Bring a folder from this computer as a safe copy or edit it in place, then
  send changes back with **Make it live** after an Allow on a card.

</details>

Each request shows what it cost and each page has a running total, kept apart as charged,
plan-equivalent and unpriced; a charged figure says whether the provider reported it or it was
calculated from a price list. When a LiteLLM gateway sends no cost for a request, the studio works
one out from the token counts and the model's rate and says "calculated by the studio".

**Export** (in a page's menu) takes the work out of the studio: one HTML file with its styles,
scripts, pictures and data inside, which opens from a double click; or a folder with a note on how
to host it, and for an app a script that starts it. A page with a light and a dark look takes a small
switch for them along, and you choose which look it opens in. Nothing is published for you.

Detail: [what you can make, skills and connectors](studio2/docs/features.md) ·
[bringing an app and making it live](studio2/docs/apps.md).

## Examples

**Eight finished pages come with the studio.** The home page lists them (reports, dashboards, explainers
and a 3D scene, each with the model, the time it took and its sources); **Open a copy** makes one
yours to read, change or draw on. The saved text of their sources is not included (it is other
people's writing), so a check on a copy fetches each source again first.

Three more real runs, recorded on 13 November 2026 on Claude Opus, waiting shown as a time-lapse.
Click a picture for the full-size video, or watch
[all three as one video](studio2/docs/demo/demo-full.mp4) (4 minutes 48 seconds).

| A sourced report from one question | Change it by hand | An app from one request |
|---|---|---|
| [![A question typed into a blank page becomes a sourced report with charts, tables and a list of what could not be confirmed](studio2/docs/demo/demo-report.gif)](studio2/docs/demo/demo-report.mp4) | [![The title is edited in place, a checklist is selected and made interactive, and a drawing on the page becomes a working calculator](studio2/docs/demo/demo-edit-draw.gif)](studio2/docs/demo/demo-edit-draw.mp4) | [![A request becomes a running app with a back end; a city is added, the app's log is opened, and a second chart is asked for by pointing at the first](studio2/docs/demo/demo-app.gif)](studio2/docs/demo/demo-app.mp4) |
| Heat pump or gas furnace in a Minneapolis winter. 21 minutes of work; 168 figures compared with their saved sources, none failed. | Retype the title, turn a checklist into tick boxes (37 s), draw a calculator (76 s). | A weather comparison on live Open-Meteo data that saves its cities (1 min 49 s). |

**Deep, with Check the result** (also 13 November; the switch is now **Verify after each request**):
[the run as a video](studio2/docs/demo/demo-deep-check.mp4) (80 seconds, [GIF](studio2/docs/demo/demo-deep-check.gif)).
The five-year cost of an electric car against a petrol car took 25 minutes 38 seconds: six
researchers in parallel, 126 sources saved, 58 cited. The check reported 387 items, 373 matched,
13 fixed, 1 not checkable; one reported fix (a missing source entry) was not on the final page.
The copy of that page kept in the library's examples records its own check: 381 items, 372 matched.

**A live-data app from one request** (17 November):
[the run as a video](studio2/docs/demo/demo-glp1.mp4) (78 seconds, [GIF](studio2/docs/demo/demo-glp1.gif)).
A dashboard of clinical trials and FDA reports for nine obesity and diabetes drugs, on the free
ClinicalTrials.gov and openFDA APIs, took 26 minutes 2 seconds at Deep with the check on: a back
end of its own, 1,763 trials, filters, a map and a timeline. The check reported 38 items, 29
matched, 9 fixed, none left wrong. [Its files](studio2/docs/examples/glp1-race/) are in the
repository and run on their own.

A match means the words are in the saved source, not that the source is right. Full captions
and what the runs would have cost at API prices: [examples](studio2/docs/examples.md).

## Safety

- The agent runs commands as you, like a coding agent in a terminal. So does a project's back end.
- Risky shell commands ask first; file writes outside the project are refused. These rules read
  the command text. They catch ordinary mistakes; they are not a sandbox.
- Making an app live and buying generated media ask every time.
- **Never put it on a public address as it is.** There are no user accounts and no isolation
  between projects yet, so whoever can open the studio can run commands on the machine.
- **Sharing is for people you trust.** A shared studio sits behind a gate that signs people in;
  everyone let in can still run commands on your machine, as you.
- **The agent could get past the rules if it set out to.** Commands that reach the studio's own
  interface, keys on the machine or another project always ask, but they are read as text; a
  program the agent writes first can get past them.
- A paid model account has no spending limit inside the studio; set one at the provider.

Full text: [safety and limits](studio2/docs/safety.md).

## What it cannot do yet

- On Linux only Red Hat has been run (by the owner); Debian and Ubuntu have not. Phones and tablets have not been tried on a real device.
- No accounts, isolation or hosting. A shared studio lets people you trust in through a gate, but
  their requests run as you on your machine.
- No request has been made with a real provider key, or on Bedrock, Vertex or Foundry.
- Only Next.js and Vite apps have been attached for real. No real app has been made live yet.
- A restart ends running requests.
- Redshift and MySQL are untested; MongoDB is not supported. Office files have not been opened in
  real PowerPoint, Word or Excel.

The full list is in [safety and limits](studio2/docs/safety.md).

## Where things are

| Path | What |
|---|---|
| [`studio2/`](studio2/) | The studio: server, interface, the library the agent is given, tests |
| [`studio2/docs/`](studio2/docs/) | The detail moved off this page: [install](studio2/docs/install.md), [models](studio2/docs/models.md), [features](studio2/docs/features.md), [apps](studio2/docs/apps.md), [safety](studio2/docs/safety.md), [credentials](studio2/docs/credentials.md), [examples](studio2/docs/examples.md) |
| [`studio2/README.md`](studio2/README.md) | For developers: layout, running from source, tests, every setting |
| [`studio2/ATTACH.md`](studio2/ATTACH.md) | Attaching an existing app and making it live, in detail |
| [`studio2/CONTRACT.md`](studio2/CONTRACT.md) | The API and event contract: an index of the files by area in `studio2/contract/` |
| `data/studio2/` | Your projects, one folder each with its own git history. Not in the repository; back it up yourself |

An earlier studio, a document engine, used to live in this repository beside this one. It was
removed on 13 November 2026 and is not part of this copy.

## Licence and status

MIT; see [LICENSE](LICENSE). Four skill folders in `studio2/library/skills` (`docx`, `pptx`, `xlsx`, `pdf`) are Anthropic's and stay under the Apache License 2.0: see [THIRD_PARTY.md](studio2/library/skills/THIRD_PARTY.md) and the `LICENSE.txt` in each. The diagram renderer kept in `studio2/server/studio2_server/static/vendor/mermaid` is Mermaid's, unchanged, under its own MIT licence: see the `LICENSE` and `THIRD_PARTY.md` there. This is a copy of a working repository, published for people to read and try. The plan and the working notes are kept in the working repository and are not part of this copy; these pages say what has been run and what has not.
