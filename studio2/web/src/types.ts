// Types mirrored from studio2/CONTRACT.md. Keep the two in step.

export interface Project {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  port: number;
  preview_url: string;
  connection: string;
  model: string | null;
  /** The remembered depth, verify and involve-me choice. `involve` is there only from a server that knows it. */
  turn_options?: { depth?: string; verify?: boolean; involve?: number } | null;
  session_id: string | null;
  running_turn: string | null;
  head: string;
  /** A name the studio offers while the page is still called "Untitled"; null when none is on offer. */
  name_suggestion?: string | null;
  /** Step 2. Absent on a Step 1 server. */
  app?: ProjectApp;
  /** Step 2: whether risky shell commands wait for the user. Default `ask`. */
  approvals?: Approvals;
  /** Step 2b: ids of the data sources attached to this project. */
  data_sources?: string[];
  /** The template this project follows (its files are in `template/`), or null. */
  uses_template?: { id: string; label: string; kind: string } | null;
  /** The example that comes with the studio this project is a copy of. */
  from_example?: string | null;
  /** Step 3: only the person's deviations from the default skills / MCP servers. */
  library?: { skills: Record<string, boolean>; mcp_servers: Record<string, boolean> };
  /** Step 3k: where an app brought in by its folder came from; null otherwise. */
  attach?: AttachRecord | null;
  /** Step 3k: an in-place app's declaration (replaces studio.json); null otherwise. */
  app_config?: { run?: string; restart?: string; address?: string } | null;
  /** Step 3l: how this attached project is made live; null for other projects. */
  ship?: ShipView | null;
  /** The agent's looks carry the person's sign-in (effective value; on a shared studio the asking person's own). */
  signed_in_looks?: boolean;
  /** Context from this computer: folders, files and addresses the agent reads (absent on an older server). */
  context?: ContextItem[];
  /** What the person always wants in this project, in their words; "" when none (absent on an older server). */
  instructions?: string;
}

// ---- Step 3l: make it live -------------------------------------------------------

export type ShipMethod = "branch" | "merge" | "files" | "none";

export interface ShipRecipe {
  checks: string[];
  method: ShipMethod;
  after: string[];
  address: string | null;
  protected: string[];
  /** Commands after going back; null = the after-commands again. */
  back: string[] | null;
  timeout: number;
  notes: string;
}

export interface ShipCommandResult {
  command: string;
  exit_code: number | null;
  output: string;
  duration_ms: number;
  timed_out: boolean;
}

export interface ShipCard {
  ship_id: string;
  method: ShipMethod;
  method_label: string;
  where: string;
  head: string;
  base: string | null;
  files: FileChange[];
  files_more: number;
  checks: ShipCommandResult[];
  writes: string[];
  commands: { command: string; where: string }[];
  address: string | null;
  protected: string[];
  needs_name: boolean;
  project_name: string;
  going_back: string;
  limits: string[];
  merge_help: string | null;
}

export interface ShipLast {
  ship_id: string;
  result: ShipResult;
  at: string;
  head: string;
  method: ShipMethod;
}

export interface ShipView {
  available: boolean;
  methods: ShipMethod[];
  recipe: ShipRecipe | null;
  confirmed: boolean;
  confirmed_by: string | null;
  confirmed_at: string | null;
  last: ShipLast | null;
  running: string | null;
  card: ShipCard | null;
}

export type ShipResult =
  | "shipped"
  | "denied"
  | "checks_failed"
  | "refused"
  | "rolled_back"
  | "back_failed"
  | "failed"
  | "interrupted";

export interface ShipRecord {
  id: string;
  project: string;
  by: "person" | "agent" | string;
  turn_id: string | null;
  started_at: string;
  finished_at: string | null;
  phase: string;
  result: ShipResult | null;
  message: string | null;
  recipe: ShipRecipe;
  attach: { mode: AttachMode; path: string; kind: string; branch: string | null; studio_branch: string | null };
  plan: { method: ShipMethod; base: string | null; head: string; where: string; writes: string[] };
  files: FileChange[];
  files_more: number;
  checks: ShipCommandResult[];
  decision: { decision: "allow" | "deny"; at: string; by: string; protected: string[] } | null;
  applied: string[];
  after: ShipCommandResult[];
  address: { ok: boolean; address: string; status: number | null; attempts: string[] } | null;
  back: string[];
  back_after: ShipCommandResult[];
}

// ---- Step 3k: bring an app by its folder ------------------------------------------

export type AttachMode = "copy" | "in_place";

export interface FileChange {
  path: string;
  status: "added" | "modified" | "deleted" | "untracked" | string;
}

export interface AttachRecord {
  mode: AttachMode;
  path: string;
  kind: "git" | "folder";
  framework: string | null;
  branch: string | null;
  started_from: string | null;
  studio_branch: string | null;
  import_commit: string;
  uncommitted: FileChange[];
  included_uncommitted: boolean;
  env_files: string[];
  /** Ticked key files the copy did not take, with why (absent in records made before it was added). */
  env_skipped?: { name: string; reason: string }[];
  install: string | null;
  address: string | null;
  attached_at: string;
}

/** `POST /api/apps/inspect`. */
export interface Inspection {
  path: string;
  name: string;
  exists: boolean;
  readable: boolean;
  writable: boolean;
  git: { branch: string | null; head: string | null; subject: string; uncommitted: FileChange[]; uncommitted_more: number } | null;
  framework: { id: string; label: string } | null;
  run: string | null;
  package_manager: string | null;
  install: string | null;
  env_files: string[];
  size: { files: number; bytes: number; history_bytes: number; partial: boolean };
  refused: { copy: string | null; in_place: string | null };
  /** Git LFS files found (the note in `notes` says what they mean); null when there are none. */
  lfs?: { files: number; names: string[]; not_here: string[]; not_here_count: number } | null;
  notes: string[];
}

/** `POST /api/projects/attach`. */
export interface AttachRequest {
  path: string;
  mode: AttachMode;
  name?: string;
  run?: string;
  address?: string;
  env_files?: string[];
  include_uncommitted?: boolean;
}

// ---- Step 2b: library and data sources ------------------------------------------

export interface LibraryTool {
  id: string;
  label: string;
  description: string;
  available: boolean;
  note: string | null;
}

export type SkillSource = "studio" | "yours" | "machine" | "built-in";

export interface LibrarySkill {
  /** Step 3: `studio:deep-research`, `yours:…`, `machine:…`. */
  id: string;
  name?: string;
  label: string;
  description: string;
  source: SkillSource | string;
  /** On by default in every project (studio and yours). */
  default?: boolean;
  /** Step 3o: where it comes from ("Plugin pdf@anthropic", …). */
  origin?: string | null;
}

/** `GET /api/skills/{name}`: one of the person's own skills, whole. */
export interface SkillDetail extends LibrarySkill {
  body: string;
  files: { path: string; size: number }[];
}

/** `POST /api/skills/import?dry_run=1`: what a skill file holds; nothing has been written. */
export interface SkillImportPreview {
  name: string;
  description: string;
  /** How the instructions begin (at most 1,200 characters). */
  body_start: string;
  files: { path: string; size: number }[];
  /** Files a program could run. */
  scripts: string[];
  size: number;
  /** A skill of the person's has this name. */
  exists: boolean;
  /** One of the studio's own skills has this name. */
  taken_by_studio: boolean;
}

/** How a skill's file can be shown: as text, as a picture, or not at all (export to open it). */
export type SkillFileKind = "text" | "picture" | "other";

/** One file of a skill in `GET /api/library/skills/detail`. */
export interface SkillFile {
  path: string;
  size: number;
  kind: SkillFileKind | string;
  /** A file a program could run (a script type, or marked executable). */
  script: boolean;
}

/** `GET /api/library/skills/detail?id=…`: any skill in the index, whole. */
export interface SkillFull extends LibrarySkill {
  enabled?: boolean;
  /** The instructions without their front matter (at most 200,000 characters). */
  body: string;
  body_cut: boolean;
  /** What else the front matter says, as written. */
  front: Record<string, string>;
  /** Every file, SKILL.md first, then by path. */
  files: SkillFile[];
  scripts: string[];
  /** The folder's size in bytes. */
  size: number;
  /** The person made or copied it: it can be changed. */
  yours: boolean;
  picked: number;
  used: number;
  last_used: string | null;
}

/** `GET /api/library/skills/file?id=…&path=…`: `text` and `cut` only for a text file. */
export interface SkillFileContent extends SkillFile {
  text?: string;
  cut?: boolean;
}

/** `POST /api/library/skills/ask`. */
export interface SkillAskAccepted {
  project_id: string;
  turn_id: string;
}

export interface LibraryAgent {
  name: string;
  description: string;
}

/** A tool of the studio's own MCP server (`mcp__studio__<name>`). */
export interface StudioTool {
  name: string;
  description: string;
  available: boolean;
  note: string | null;
}

export type McpSource = "yours" | "machine" | "suggested";

export interface McpTestResult {
  ok: boolean;
  message: string;
  tools: { name: string; description: string }[];
}

export interface McpServer {
  id: string;
  name: string;
  label: string | null;
  transport: "http" | "stdio" | string;
  url: string | null;
  command: string | null;
  args: string[];
  /** Header (http) or environment (stdio) names; the values are never sent to the browser. */
  secret_names: string[];
  source: McpSource | string;
  description: string | null;
  last_test: { ok: boolean; at: string; message: string; tools: { name: string; description: string }[] } | null;
  /** Step 3o. */
  origin?: string | null;
  state?: ConnectorState;
  fix?: string | null;
  plugin_enabled?: boolean;
}

/** `check` on a suggested package: what its registry says (`found` null: the registry could not be reached). */
export interface PackageCheck {
  kind: "npm" | "pypi";
  package: string;
  found: boolean | null;
  version: string | null;
  description: string | null;
  /** When the latest version was published. */
  published: string | null;
  /** When the package's first version was published. */
  first_published: string | null;
  /** npm's count for the last seven days; null for PyPI. */
  downloads_week: number | null;
  repository: string | null;
}

/** `check` on a suggested web address: asked once with no key (`found` null: not asked). */
export interface AddressCheck {
  kind: "address";
  found: boolean | null;
  status: number | null;
}

export type SuggestionCheck = PackageCheck | AddressCheck;

/** One connector a model suggested, from memory, with what the studio checked. */
export interface McpSuggestion {
  name: string;
  label: string;
  description: string;
  transport: "http" | "stdio" | string;
  url: string | null;
  command: string | null;
  args: string[];
  /** Header (address) or environment (package) names, each with where the value comes from. */
  secrets: { name: string; where: string }[];
  why: string;
  /** It signs in through a browser: added to the agent program, not in the studio. */
  sign_in: boolean;
  check: SuggestionCheck | null;
}

/** `POST /api/mcp-servers/suggest`. */
export interface McpSuggestAnswer {
  have: {
    id: string;
    name: string;
    label: string | null;
    source: string;
    origin: string | null;
    description: string | null;
    state?: ConnectorState;
    fix: string | null;
  }[];
  suggestions: McpSuggestion[];
  left_out: { label: string; reason: string }[];
  asked: { connection: string; model: string } | null;
  note: string | null;
}

/** For `save_skill` only: the approval card's structured detail. */
export interface SkillApprovalInfo {
  description: string;
  body: string;
  files: { path: string; size: number; script: boolean; replaces: boolean }[];
  scripts: { path: string; text: string; lines: number; replaces: boolean }[];
  removed: string[];
  kept: string[];
  kept_scripts: string[];
}

/** Body of `POST /api/mcp-servers`; PATCH takes any subset. */
export interface McpServerInput {
  name: string;
  label?: string;
  transport: "http" | "stdio";
  url?: string;
  command?: string;
  args?: string[];
  headers?: Record<string, string>;
  env?: Record<string, string>;
  description?: string;
}

/** Step 3o: this project's word about an item (true always, false never, null left to the studio). */
export type ProjectChoice = boolean | null;
/** Step 3o: the whole machine's word about an item. */
export type MachinePref = "always" | "never" | null;

export interface ProjectLibrary {
  skills: (LibrarySkill & { enabled: boolean; choice?: ProjectChoice; pref?: MachinePref })[];
  mcp_servers: (McpServer & { enabled: boolean; choice?: ProjectChoice; pref?: MachinePref })[];
  /** Step 3o: connectors the assistant asked for in an earlier request. */
  requested?: string[];
  /** Step 3o: the last `library_picked` of this project, with `at`. */
  last_pick?: (LibraryPick & { at?: string }) | null;
}

// ---- Step 3o: a library that picks for itself ----------------------------------------

export type ConnectorState = "ok" | "needs-auth" | "failed" | "needs-setting" | null;

/** `index` in `GET /api/library`, `GET /api/library/items` and `POST /api/library/refresh`. */
export interface LibraryIndex {
  skills: number;
  agents: number;
  connectors: number;
  by_source: {
    skills: Record<string, number>;
    agents: Record<string, number>;
    connectors: Record<string, number>;
  };
  plugins: number;
  plugins_enabled: number;
  duplicates: number;
  built_at: string | null;
  build_ms: number | null;
}

export interface LibraryItem {
  id: string;
  name: string;
  label: string;
  description: string | null;
  source: string;
  origin?: string | null;
  /** Skills and agents: false when their plugin is switched off in Claude Code. */
  enabled?: boolean;
  size?: number;
  files?: number;
  pref?: MachinePref;
  choice?: ProjectChoice;
  picked?: number;
  used?: number;
  benched?: boolean;
  // connectors
  transport?: string;
  url?: string | null;
  command?: string | null;
  state?: ConnectorState;
  fix?: string | null;
  missing?: string[];
  plugin_enabled?: boolean;
}

export type LibraryItemKind = "skills" | "agents" | "connectors";

/** `GET /api/library/items`. */
export interface LibraryItemsPage {
  items: LibraryItem[];
  total: number;
  offset: number;
  limit: number;
  counts: Record<string, number>;
  index: LibraryIndex;
}

export interface LibraryPrefs {
  skills: Record<string, "always" | "never">;
  mcp_servers: Record<string, "always" | "never">;
}

export interface PickedSkill {
  id: string;
  name: string;
  label: string;
  source: string;
  origin: string | null;
  how: "pinned" | "earlier" | "all" | "picked" | string;
  reason: string | null;
}

export interface PickedConnector {
  id: string;
  name: string;
  label: string;
  source: string;
  origin: string | null;
  how: "pinned" | "requested" | "picked" | string;
  reason: string | null;
  state?: ConnectorState;
  fix?: string | null;
}

/** The body of a `library_picked` event (and a project's `last_pick`). */
export interface LibraryPick {
  mode: "model" | "words" | "all" | "none" | string;
  skills: PickedSkill[];
  connectors: PickedConnector[];
  library_skills?: number;
  considered?: number;
  loaded_skills?: number;
  left_out?: number;
  list_chars?: number;
  budget_chars?: number;
  description_cap?: number | null;
  ms?: number;
  total_ms?: number;
  note?: string | null;
}

export type DataKind = "postgres" | "redshift" | "mysql";

export interface DataKindInfo {
  kind: DataKind | string;
  label: string;
  default_port: number;
  available: boolean;
  note: string | null;
}

/** `GET /api/library`. */
export interface Library {
  connections: Connection[];
  tools: LibraryTool[];
  skills: LibrarySkill[];
  /** Step 3. */
  agents?: LibraryAgent[];
  /** Step 3. */
  studio_tools?: StudioTool[];
  mcp_servers: McpServer[];
  templates: Template[];
  data_kinds: DataKindInfo[];
  /** When the last agent session reported its built-in skills and MCP servers; null before the first run. */
  observed_at: string | null;
  /** Step 3o: what was found on this computer. */
  index?: LibraryIndex;
  /** Step 3o: the whole machine's always / never. */
  prefs?: LibraryPrefs;
}

export type SslMode = "disable" | "prefer" | "require" | "verify-full";

export interface DataSourceTestResult {
  ok: boolean;
  message: string;
  /** "ca_changed": refused because the CA file changed; type the password again to trust it. */
  code?: string;
  server_version?: string | null;
  tables?: number | null;
}

export interface DataSource {
  id: string;
  name: string;
  kind: DataKind | string;
  host: string;
  port: number;
  database: string;
  user: string;
  ssl: SslMode | string;
  /** A PEM certificate file on the studio's computer that verify-full trusts; null = public authorities. */
  ca_file?: string | null;
  has_password: boolean;
  created_at: string;
  /** `code: "ca_changed"`: the CA file changed since the password was saved (CONTRACT.md, "Data sources"). */
  last_test: { ok: boolean; at: string; message: string; code?: string } | null;
}

export interface ProjectDataSource extends DataSource {
  attached: boolean;
}

/** Body of create / test-before-saving; PATCH takes any subset. `password: ""` on PATCH removes it. */
export interface DataSourceInput {
  name: string;
  kind: string;
  host: string;
  port?: number;
  database: string;
  user: string;
  password?: string;
  ssl?: string;
  /** `""` on PATCH removes it. */
  ca_file?: string;
}

export type Approvals = "ask" | "allow";

// ---- Step 2: the project's own app (`studio.json`) -------------------------------

export type AppState = "none" | "starting" | "running" | "stopped" | "crashed" | "external";

/** `Project.app`: the short form carried on every project record. */
export interface ProjectApp {
  configured: boolean;
  state: AppState | string;
}

/** `GET /api/projects/{id}/app`. */
export interface AppInfo {
  configured: boolean;
  run: string | null;
  state: AppState | string;
  pid: number | null;
  port: number | null;
  exit_code: number | null;
  started_at: string | null;
  error: string | null;
  last_line: number | null;
  /** Step 3k: a server the studio did not start (state `external`). */
  address?: string | null;
  /** Step 3k: true while an attached app's first start installs its packages. */
  installing?: boolean;
  /** True while an app is still starting past the time a start usually takes (it has not exited). */
  slow?: boolean;
  /** True once the studio has said the app is running but not answering on its port. */
  not_answering?: boolean;
}

export interface AppLogLine {
  n: number;
  text: string;
}

/** `GET /api/projects/{id}/app/logs?after=<n>`. */
export interface AppLogs {
  lines: AppLogLine[];
  last: number;
}

export type TemplateKind = "page" | "app" | "deck" | "workbook" | "document";

export interface Template {
  id: string;
  label: string;
  description: string;
  /** True when the template has a back end. */
  app: boolean;
  /** `studio` (built in) or `yours` (saved by the person). Absent on older servers: built in. */
  source?: "studio" | "yours" | string;
  kind?: TemplateKind | string;
  /** `copy`: the project starts as these files. `pattern`: the agent follows them; the page starts empty. */
  mode?: "copy" | "pattern" | string;
  created_at?: string;
  from_project?: string | null;
  files?: number;
  bytes?: number;
  /** A studio-origin URL of the preview image, or null. */
  preview?: string | null;
  main?: string | null;
  imported?: boolean;
  has_code?: boolean;
}

export interface ModelOption {
  id: string;
  label: string;
  /** Step 3n. Not a Claude model, reached through something that translates for it. */
  experimental?: boolean;
}

export interface Connection {
  id: string;
  label: string;
  kind: "claude-subscription" | "anthropic-gateway" | "litellm" | "fake" | string;
  available: boolean;
  reason: string | null;
  models: ModelOption[];
  default_model: string | null;
  /** Step 3n. Some model here is not Claude's: Claude models work best; these are experimental. */
  experimental?: boolean;
}

export interface Health {
  ok: boolean;
  version: string;
  fake: boolean;
  connections: Connection[];
  /** Voice input: whether this studio can turn a recording into text. */
  transcription?: { available: boolean; reason: string | null };
  /** Step 3m. `needed`: nothing is configured yet, so the first-run screen opens by itself. */
  setup?: { needed: boolean };
  /** Step 3m. Shared with other people: the Claude plan is switched off. */
  shared?: boolean;
  /** Whether this request is the studio owner's (always on a studio that is not shared). Absent on an older server. */
  owner?: boolean;
  /** Whether the studio's gate signed this request in with an email: on a shared studio the option
   * "Let the agent use my sign-in" is offered only then. Always true when not shared; absent on an older server. */
  person?: boolean;
  /** The guide and the benchmarks are served by this studio under `/site/`. */
  site?: boolean;
  /** The page server answers the sign-in trip for a page with its own address (an older server does not). */
  page_sign_in?: boolean;
  /** Which code the server runs and whether newer code is on disk. Absent on a server started before it said. */
  build?: import("./buildNotice").Build | null;
  /** Requests running now over all projects, and how many may (`limit` 0: no limit). Absent on an older server. */
  turns?: { running: number; limit: number };
}

export interface FileEntry {
  path: string;
  size: number;
  modified_at: string;
}

// -- find (CONTRACT.md, "Find words in a project's pages and across projects") ---------------------

/** One matching heading or block of text in a page. */
export interface FindHit {
  kind: "heading" | "text";
  /** The nearest h1-h4 above the hit; null before the first one and for a heading hit. */
  section: string | null;
  /** Plain text around the first match, `…` where it was cut. The client bolds the matched words. */
  snippet: string;
}

/** A page or note with matches. */
export interface FindPage {
  /** Relative to the project's folder. */
  path: string;
  /** The `<title>`, else the first heading, else null. */
  title: string | null;
  hits: FindHit[];
  /** Hits found and not listed. */
  more: number;
}

/** `GET /api/projects/{id}/find?q=`. */
export interface ProjectFind {
  query: string;
  /** An attached app: its files are not read, so `pages` is empty. */
  attached: boolean;
  pages: FindPage[];
  /** A limit was reached (file size, file count, pages, time): not everything was searched. */
  capped: boolean;
}

/** A matching chat line: the person's message or the agent's words. */
export interface FindChatHit {
  /** The event that starts the line. */
  seq: number;
  role: "person" | "agent";
  snippet: string;
  /** When it was said (ISO time). */
  at: string;
}

export interface FindProject {
  id: string;
  name: string;
  name_match: boolean;
  attached: boolean;
  /** At most 3, each with at most 3 hits. */
  pages: FindPage[];
  /** At most 3, newest first. */
  chat: FindChatHit[];
  /** Found and not listed. */
  more: { pages: number; chat: number };
}

/** `GET /api/find?q=`: projects whose name matches first. */
export interface StudioFind {
  query: string;
  projects: FindProject[];
  capped: boolean;
}

export interface FileContent {
  path: string;
  content: string;
  hash: string;
}

export interface FileChange {
  path: string;
  status: string;
}

export type VersionKind = "init" | "agent" | "user" | "restore";

export interface Version {
  sha: string;
  kind: VersionKind | string;
  message: string;
  created_at: string;
  files: FileChange[];
}

export interface VersionDiff {
  sha: string;
  diff: string;
  truncated: boolean;
}

export interface Selection {
  path: string;
  selector: string;
  tag: string;
  text: string;
  html: string;
  /** Where the app's framework says the element comes from (a component or a file); "" when unknown. */
  source?: string;
}

export type Mode = "browse" | "select" | "edit" | "draw";

// ---- Draw on the page (bridge `drawing`, `POST …/drawings`) ----------------------------

/** `pan` lets everything through (scroll and use the page); `move` drags an element to a new place. */
export type DrawTool = "pen" | "box" | "note" | "move" | "pan";

/** A mark the person drew. Only the fields the shell reads are typed; the rest travels as is. */
export interface DrawingMark {
  n: number;
  kind: "stroke" | "note" | string;
  color?: string;
  text?: string;
  [key: string]: unknown;
}

/** The bridge's Drawing: sent back to the server unchanged. */
export interface Drawing {
  path: string;
  viewport: { width: number; height: number };
  dark?: boolean;
  page?: { width: number; height: number };
  marks: DrawingMark[];
  [key: string]: unknown;
}

/** `POST /api/projects/{id}/drawings`. */
export interface DrawingSaved {
  path: string;
  images: string[];
  marks: number;
  rendered: boolean;
  note: string | null;
}

// ---- Events ---------------------------------------------------------------

interface EventBase {
  seq: number;
  ts: string;
  turn_id: string | null;
}

export type ToolKind = "read" | "edit" | "execute" | "search" | "fetch" | "agent" | "think" | "other";

/** One item of a `plan` event. The studio's `set_plan` maps doing → in_progress and done → completed. */
export interface PlanEntry {
  content: string;
  status: "pending" | "in_progress" | "completed" | string;
}

export interface Usage {
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  duration_ms: number | null;
  /**
   * Step 2. True: `cost_usd` is what the tokens would have cost at API prices
   * (subscription), not a charge. Absent on events written before Step 2.
   */
  cost_estimated?: boolean;
  /**
   * The conversation's running total after this turn, as the agent program reported it. When it is
   * present `cost_usd` is this turn's own part; turns written before it carry the running total in
   * `cost_usd` itself.
   */
  session_cost_usd?: number;
  /** A gateway turn whose price is still being read from the gateway's spend log. */
  cost_pending?: boolean;
  /** Where the figure is from: `reported` by the provider, `calculated` from a price list, `backup` (the studio's own arithmetic), or `plan`. */
  cost_basis?: string | null;
  /** The part of the figure the studio worked out itself, because the route sent no cost. */
  backup?: CostBackup | null;
  /** Requests the route reported no price for. */
  unpriced_requests?: number;
  /** Where a gateway turn's price came from (`gateway`, `recovered`) and, when there is none, why. */
  cost_source?: string | null;
  cost_reason?: string | null;
}

export interface TurnStartedEvent extends EventBase {
  type: "turn_started";
  text: string;
  selection: Selection | null;
  connection: string | null;
  model: string | null;
  /** Step 2: workspace paths attached to the message. */
  attachments?: string[];
  /** Step 2: set when this turn was a queued message. */
  queued_id?: string | null;
  /** How much to do and whether to verify (absent in older logs = standard, off). */
  options?: { depth?: string; verify?: boolean; involve?: number; check_only?: boolean; polish?: boolean };
}
/** The result of a verification the person asked for (`report_verification`). */
export interface VerificationEvent extends EventBase {
  type: "verification";
  checked: number;
  passed: number;
  fixed: number;
  failed: number;
  unverifiable: number;
  summary?: string;
  findings: { what: string; where: string; status: string; note: string }[];
  findings_total?: number;
  findings_cut?: number;
}
/** Chips under a finished request (CONTRACT.md, "Suggested next steps"); a tap only fills the chat box. */
export interface NextStepsEvent extends EventBase {
  type: "next_steps";
  steps: { id: string; from: string; label: string; text: string; options?: Record<string, unknown> }[];
}
/** The studio's own page check, run once after a reported verification (never sends the agent back). */
export interface VerificationRecheckEvent extends EventBase {
  type: "verification_recheck";
  pages: {
    page: string;
    /** "file": an Office or PDF file the file check read (CONTRACT.md, "Verify content reaches files"). */
    kind?: "page" | "file";
    checked: number;
    verified: number;
    derived: number;
    failed: number;
    cited_not_listed: number;
    source_list: boolean;
    /** Files only. */
    found?: number;
    not_found?: number;
    rounded?: number;
    error: string | null;
  }[];
  problems: { page: string; kind?: "page" | "file"; what: string; where: string; why: string }[];
  problems_total: number;
  problems_cut: number;
  /** Pages and files past the re-check's caps that it did not read (Very large documents). */
  not_rechecked?: string[];
  agrees: boolean;
}
/** Step 3o: what the studio picked from the library for this request. */
export interface LibraryPickedEvent extends EventBase, LibraryPick {
  type: "library_picked";
}
export interface MessageChunkEvent extends EventBase {
  type: "message_chunk";
  message_id: string;
  text: string;
}
export interface ThoughtChunkEvent extends EventBase {
  type: "thought_chunk";
  message_id: string;
  text: string;
}
export interface ToolCallEvent extends EventBase {
  type: "tool_call";
  tool_id: string;
  name: string;
  kind: ToolKind | string;
  title: string;
  input: unknown;
  parent_tool_id: string | null;
}
export interface ToolResultEvent extends EventBase {
  type: "tool_result";
  tool_id: string;
  status: "ok" | "error" | string;
  summary: string | null;
}
export interface PlanEvent extends EventBase {
  type: "plan";
  entries: PlanEntry[];
  /** "set_plan" for the project's plan; absent for the agent program's own task list (TodoWrite, TaskCreate). */
  source?: string;
}
export interface FilesChangedEvent extends EventBase {
  type: "files_changed";
  paths: string[];
}
export interface CheckpointEvent extends EventBase {
  type: "checkpoint";
  sha: string;
  kind: VersionKind | string;
  message: string;
  files: FileChange[];
  /** Files too large for versions, left out of this one (at most 50, largest first); absent when none. */
  left_out?: LeftOutFile[];
  /** How many were left out in all. */
  left_out_count?: number;
}
/** A file the studio did not save in a version because of its size (CONTRACT.md, "Files too large for versions"). */
export interface LeftOutFile {
  path: string;
  size: number;
}
export interface TurnFinishedEvent extends EventBase {
  type: "turn_finished";
  status: "completed" | "stopped" | "failed" | string;
  error: string | null;
  usage: Partial<Usage> | null;
  session_id: string | null;
}
/** Written after `turn_finished`: what the gateway's own spend log says the turn cost. */
export interface TurnCostEvent extends EventBase {
  type: "turn_cost";
  cost_usd: number | null;
  requests: number;
  unpriced: number;
  source: "gateway" | "recovered" | "unavailable" | string;
  reason: string | null;
  basis?: string | null;
  backup?: CostBackup | null;
}
export interface NoticeEvent extends EventBase {
  type: "notice";
  level: "info" | "warning" | "error" | string;
  message: string;
}

export interface TurnQueuedEvent extends EventBase {
  type: "turn_queued";
  queued_id: string;
  text: string;
  selection: Selection | null;
  attachments: string[];
  connection: string | null;
  model: string | null;
}
export interface TurnUnqueuedEvent extends EventBase {
  type: "turn_unqueued";
  queued_id: string;
  reason: "cancelled" | "stopped" | "restart" | string;
  text?: string;
}
export interface ApprovalRequestEvent extends EventBase {
  type: "approval_request";
  approval_id: string;
  tool: string;
  title: string;
  detail: string;
  reason: string;
  /** `save_skill` only (older events have none). */
  skill?: SkillApprovalInfo | null;
  /** What an agent may not reach: on a shared studio only its owner may allow it. */
  guarded?: boolean;
  /** Shared studio: only its owner may allow this card (the server decides; CONTRACT.md). */
  owner_only?: boolean;
}
export interface ApprovalResolvedEvent extends EventBase {
  type: "approval_resolved";
  approval_id: string;
  decision: "allow" | "deny" | string;
  by: "user" | "turn_end" | string;
}
export interface QuestionRequestEvent extends EventBase {
  type: "question_request";
  question_id: string;
  kind?: string;
  title?: string;
  summary?: string;
  references?: unknown;
  questions: unknown;
  why?: string;
}
export interface QuestionResolvedEvent extends EventBase {
  type: "question_resolved";
  question_id: string;
  by: "user" | "turn_end" | string;
  skipped: boolean;
  answers: unknown;
}
export interface AppStatusEvent extends EventBase {
  type: "app_status";
  state: AppState | string;
  exit_code: number | null;
  run: string | null;
}

export type ShipStepName = "check" | "apply" | "after" | "address" | "back" | "back_after";

export interface ShipRecipeEvent extends EventBase {
  type: "ship_recipe";
  recipe: ShipRecipe;
  confirmed_by: string;
}
export interface ShipStartedEvent extends EventBase {
  type: "ship_started";
  ship_id: string;
  by: string;
  method: ShipMethod;
  base: string | null;
  head: string;
  files: FileChange[];
  files_more: number;
}
export interface ShipStepEvent extends EventBase {
  type: "ship_step";
  ship_id: string;
  step: ShipStepName;
  state: "running" | "ok" | "failed";
  index?: number;
  command?: string;
  exit_code?: number | null;
  output?: string;
  duration_ms?: number;
  lines?: string[];
  address?: string;
  attempts?: string[];
}
export interface ShipReadyEvent extends EventBase {
  type: "ship_ready";
  ship_id: string;
  card: ShipCard;
}
export interface ShipDecidedEvent extends EventBase {
  type: "ship_decided";
  ship_id: string;
  decision: "allow" | "deny";
}
export interface ShipFinishedEvent extends EventBase {
  type: "ship_finished";
  ship_id: string;
  result: ShipResult;
  message: string;
  merge_help: string | null;
}
export type ShipEvent =
  | ShipRecipeEvent
  | ShipStartedEvent
  | ShipStepEvent
  | ShipReadyEvent
  | ShipDecidedEvent
  | ShipFinishedEvent;

export type StudioEvent =
  | TurnStartedEvent
  | VerificationEvent
  | VerificationRecheckEvent
  | NextStepsEvent
  | LibraryPickedEvent
  | MessageChunkEvent
  | ThoughtChunkEvent
  | ToolCallEvent
  | ToolResultEvent
  | PlanEvent
  | FilesChangedEvent
  | CheckpointEvent
  | TurnFinishedEvent
  | TurnCostEvent
  | NoticeEvent
  | TurnQueuedEvent
  | TurnUnqueuedEvent
  | QuestionRequestEvent
  | QuestionResolvedEvent
  | ApprovalRequestEvent
  | ApprovalResolvedEvent
  | AppStatusEvent
  | ShipEvent;

// ---- Bridge (preview iframe ⇄ shell) ---------------------------------------

export interface BridgeReady {
  source: "studio-bridge";
  type: "ready";
  path: string;
  title: string;
}
export interface BridgeSelect extends Selection {
  source: "studio-bridge";
  type: "select";
}
export interface BridgeTextEdit {
  source: "studio-bridge";
  type: "text-edit";
  path: string;
  selector: string;
  tag?: string;
  before_text: string;
  after_text: string;
}
export interface BridgeNavigate {
  source: "studio-bridge";
  type: "navigate";
  path: string;
}
export type BridgeMessage = BridgeReady | BridgeSelect | BridgeTextEdit | BridgeNavigate;

export interface TextEdit {
  path: string;
  selector: string;
  tag: string;
  before_text: string;
  after_text: string;
}

// ---- What the requests cost (CONTRACT.md, "Cost per request and per project") ----

export type CostKind = "charged" | "plan" | "unpriced" | "pending";

/** The backup calculation: requests the studio priced itself from token counts and the model's rate. */
export interface CostBackup {
  /** How many requests; null when the whole turn was priced from its own token counts. */
  requests: number | null;
  usd: number;
  /** Whose rates: the gateway's own (`gateway`), the list that ships with the studio (`list`), or `both`. */
  rates: string;
  /** The date of the shipped list, when it was used. */
  as_of: string | null;
  /** Models whose part is not in the figure, for want of a complete rate (a turn priced from its own counts). */
  unpriced_models?: string[];
  /** The turn ended without saying what it used: the figure is at least what it cost. */
  partial?: boolean;
}

export interface CostTurn {
  turn_id: string;
  at: string;
  connection: string | null;
  model: string | null;
  kind: CostKind;
  /** Only for `charged` and `plan`. */
  cost_usd: number | null;
  /** `reported` by the provider, `calculated` from token counts and a price list, `plan`, or unknown. */
  basis: string | null;
  requests: number;
  unpriced_requests: number;
  source: string | null;
  reason: string | null;
  backup?: CostBackup | null;
}

export interface ProjectCost {
  charged_usd: number;
  /** The part of `charged_usd` the studio worked out itself (the backup calculation). */
  backup_usd?: number;
  /** The part of `charged_usd` that was calculated from a price list, not reported by the provider. */
  calculated_usd: number;
  plan_equivalent_usd: number;
  unpriced_turns: number;
  unpriced_requests: number;
  pending_turns: number;
  turns: CostTurn[];
}

export interface CostRecovery {
  recovered: number;
  unmatched: number;
  reason: string | null;
}

// ---- context from this computer (CONTRACT.md, "Context from this computer") ----------------

export type ContextKind = "folder" | "file" | "address";

/** What a folder's inspection found. `top` and `top_more` only in an inspection, not on an item. */
export interface ContextFolderFound {
  git: { branch: string | null; head: string | null; subject: string | null } | null;
  framework: { id: string; label: string } | null;
  /** Null (and `partial` true) when the folder could not be counted in time. */
  files: number | null;
  bytes: number | null;
  partial: boolean;
  key_files: string[];
  top?: string[];
  top_more?: number;
}

export interface ContextFileFound {
  bytes: number;
}

export interface ContextAddressFound {
  reachable: boolean;
  status: number | null;
  title: string | null;
  this_computer: boolean;
  error?: string | null;
}

export type ContextFound = ContextFolderFound | ContextFileFound | ContextAddressFound;

export interface ContextItem {
  id: string;
  kind: ContextKind;
  path: string | null;
  address: string | null;
  label: string;
  /** "" when none. */
  note: string;
  added_at: string;
  found: ContextFound | null;
}

/** In `GET /api/projects/{id}/context` only. */
export interface ContextState {
  ok: boolean;
  problem: string | null;
}

export type ContextItemWithState = ContextItem & { state?: ContextState };

export interface ContextInspection {
  kind: ContextKind;
  path: string | null;
  address: string | null;
  label: string;
  /** Null, or the sentence that says why this cannot be context (`found` is then null). */
  refused: string | null;
  found: ContextFound | null;
  notes: string[];
}
