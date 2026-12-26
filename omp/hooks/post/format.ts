/**
 * format.ts: omp layer 3, format-on-edit from Helix's languages.toml.
 *
 * Each file an `edit` or `write` touches whose language has a `formatter` in
 * the user's Helix languages.toml (or the workspace's `.helix/languages.toml`)
 * is piped through that formatter exactly as Helix's `:format` runs it: stdin ->
 * stdout, `%{file_path_absolute}` and the other cursor-free Helix variables
 * expanded, working directory = the file's directory (the nearest existing
 * one for a file in a directory a write is about to create). The formatter's own
 * project config (pyproject.toml/ruff.toml, stylua.toml, .prettierrc, ignore
 * files, ...) applies because the formatter finds it itself.
 *
 * `write`: formatted before it lands. A `tool_call` handler formats the
 * content and returns it as the call's replacement input, so the file on
 * disk, the language servers, the write's diagnostics and its hashline tag all
 * describe the formatted text. The model is told afterwards which lines
 * changed. When the write tool lands different text (it strips hashline
 * prefixes, ...) that text is formatted after it lands, like an edit's.
 *
 * `edit`: formatted after it lands (the post-edit text exists only inside the
 * edit tool). The file is rewritten when the output differs, and the model is
 * told to re-read it: the edit result's line numbers, tag and diagnostics, and
 * late LSP diagnostics for it until its next edit, describe the unformatted
 * text. omp gives an extension no way to resync its language servers; they see
 * the new text at the next `lsp` request or edit of the file.
 *
 * Languages are identified the way Helix does it (glob file-types, then the
 * extension, then the shebang). Helix's built-in languages.toml supplies the
 * file-types the user file does not repeat; it is read from the Helix source
 * tree (`$HELIX_DEFAULT_LANGUAGES`, else beside the runtime directory that
 * `$HELIX_RUNTIME` or `~/.config/helix/runtime` resolves into). Formatters come
 * only from the user/workspace files, never from the built-in defaults.
 *
 * A failing formatter leaves the file as the model wrote it, and the model is
 * told why. A UTF-8 byte order mark is kept.
 *
 * `bash`, `eval`, `resolve` (which applies an `ast_edit` preview): these change
 * files without naming them, and no TTSR rule or diagnostics-on-edit runs on
 * what they write. The `tool_call` handler records when such a call starts;
 * its `tool_result` handler finds the files changed since then (git's
 * modified and untracked files, or a bounded sweep outside git, whose mtime or
 * ctime is not older than the start; a leading `cd <dir> &&` adds that
 * directory), formats each source file as above, and tells the model which
 * files changed unchecked and to run `lsp diagnostics` on them (omp gives an
 * extension no access to its language servers). Skipped: files an edit/write
 * or an earlier check handled at their current version, files another call
 * still running may have written (the last overlapping call reports them),
 * omp's own directories, lockfiles, and languages with neither a formatter nor
 * a language server. Files a git command that puts existing content back
 * (`git stash pop`, `checkout`, ...) changed are reported, never reformatted.
 * bashInterceptor/toolInterceptor (agent/config.yml) block the common ways of
 * writing source from bash/eval before they run; this catches the rest
 * (scripts, generators, cp) after the fact.
 *
 * Every note is one `<hook name phase tool tool-call-id [file]>` element: omp
 * joins the notes of a whole batch of tool results into one message naming no
 * call, and the element says which call each belongs to and whether the hook
 * ran before it (`pre`: a write formatted before it landed) or after it. Every
 * change a formatter made is also appended to the session as a `hook_change`
 * custom entry (never sent to the model) holding the changed lines, so a
 * transcript viewer can show exactly what the hook changed. A nested call (a
 * `write`, `edit`, ... that an `eval` cell or another call's code made, not the
 * model) has an id no message names; omp puts the id of the call whose code
 * made it on the nested call's events as `parentToolCallId`, and the entry
 * copies that value, so a viewer can put the change with that call. A direct
 * call's events carry none, and its entry has no such key. The hook keeps no
 * state to work the parent out, and the note does not name it.
 *
 * Install: omp/link.sh links this file into ~/.omp/agent/hooks/post/.
 * Try it: in a scratch project, `mkdir -p .omp/hooks/post && ln -s <this file>
 * .omp/hooks/post/`, then `omp -p "write a.py with: x=[1,2 ,3]"`.
 */
import { type Dirent, existsSync, realpathSync, statSync } from "node:fs";
import { readdir, stat } from "node:fs/promises";
import { homedir, tmpdir } from "node:os";
import * as path from "node:path";
import type { ExtensionAPI } from "@oh-my-pi/pi-coding-agent";

/**
 * Per formatter run: 10 s plus 1 s per 1000 lines (fprettify needs ~7-10 s for
 * 13 500 lines), capped below the 30 s omp gives each handler: a `tool_call`
 * handler that runs out blocks the write.
 */
const FORMAT_TIMEOUT_MS = { base: 10_000, perLine: 1, max: 25_000 };
/** Lines of formatter stderr quoted back to the model on failure. */
const STDERR_LINES = 8;
const BOM = "\uFEFF";
/** Custom session entry holding what one formatter run changed; omp never sends custom entries to the model. */
const HOOK_CHANGE_ENTRY = "hook_change";
/**
 * Characters of changed lines one `hook_change` entry keeps; a larger change
 * keeps its position and line counts only. The entry is written into the
 * session file, so this bounds how much one formatter run can grow it.
 */
const MAX_CHANGE_ENTRY_CHARS = 256 * 1024;
/**
 * Tools that change files without naming them: their changes are found on disk
 * afterwards. `ast_edit` only previews; `resolve` applies the preview.
 */
const UNNAMED_WRITERS = new Set(["bash", "eval", "resolve"]);
/** Of those, the tools the model should not write source files with. */
const ADVISED_WRITERS = new Set(["bash", "eval"]);
/** Changed files one call checks; the rest are named as unchecked. */
const MAX_CHANGED_FILES = 20;
/** Formatters one check runs at a time. */
const FORMAT_POOL = 4;
/** A check starts no formatter after this long: omp drops a handler's result after 30 s. */
const CHECK_DEADLINE_MS = 12_000;
/** Entries a sweep of a directory outside git visits before it gives up and says so. */
const MAX_SWEEP_ENTRIES = 20_000;
/** Directories a sweep outside git never enters (besides every dot-directory). */
const SWEEP_SKIP = new Set([
  "node_modules",
  "target",
  "__pycache__",
  "venv",
  "dist",
  "build",
]);
/** Limit for each git command the changed-file check runs. */
const GIT_TIMEOUT_MS = 5_000;
/** git's exit status for "not a git repository". */
const GIT_NOT_A_REPO = 128;
/** Generated by package managers, never the agent's code. */
const LOCKFILES = new Set([
  "Cargo.lock",
  "package-lock.json",
  "pnpm-lock.yaml",
  "yarn.lock",
  "bun.lock",
  "uv.lock",
  "poetry.lock",
  "Pipfile.lock",
  "go.sum",
  "flake.lock",
  "composer.lock",
  "Gemfile.lock",
]);
/** git commands that put existing content back: the files they change are reported, never reformatted. */
const RESTORING_GIT =
  /\bgit\s+(?:-C\s+\S+\s+|-\S+\s+)*(?:stash|checkout|switch|restore|reset|merge|rebase|pull|cherry-pick|revert|am|apply)\b/;
/** A leading `cd <dir> &&` or `;`: omp's bash runs the rest of the command in that directory. */
const LEADING_CD = /^\s*cd\s+(?:"([^"]*)"|'([^']*)'|([^\s;&|]+))\s*(?:&&|;)/;
const AGENT_DIR = path.resolve(
  process.env.PI_CODING_AGENT_DIR || path.join(homedir(), ".omp", "agent"),
);
/**
 * omp's own directories, as given and resolved (the agent dir holds sessions,
 * databases and blobs; ~/.omp logs and caches): omp writes them during every
 * call, and their files are never the agent's code, so they are never checked.
 */
const OMP_DIRS = [
  ...new Set(
    [AGENT_DIR, path.join(homedir(), ".omp")].flatMap((dir) => [
      dir,
      realOrSelf(dir),
    ]),
  ),
];

/**
 * The kernel stamps mtimes from its coarse clock, which lags `Date.now()` by
 * up to a tick (measured: a file written right after a call started carried an
 * mtime before `Date.now()` at the start). A call's start time is therefore
 * the mtime of a stamp file written when it starts, on the same clock.
 */
const STAMP_FILE = path.join(
  tmpdir(),
  `omp-format-hook-${String(process.pid)}.stamp`,
);
/** Fallback lag allowance when the stamp file cannot be written. */
const COARSE_CLOCK_SLACK_MS = 20;

/** Now, on the clock the kernel stamps mtimes with. */
async function mtimeClockNow(): Promise<number> {
  try {
    await Bun.write(STAMP_FILE, "");
    return (await stat(STAMP_FILE)).mtimeMs;
  } catch {
    return Date.now() - COARSE_CLOCK_SLACK_MS;
  }
}

/** `dir` with symlinks resolved, or as given when it does not exist. */
function realOrSelf(dir: string): string {
  try {
    return realpathSync(dir);
  } catch {
    return dir;
  }
}

/** Whether `file` is one of omp's own directories or inside one. */
function inOmpDir(file: string): boolean {
  return OMP_DIRS.some(
    (dir) => file === dir || file.startsWith(dir + path.sep),
  );
}

/**
 * State shared by every instance of this hook in the process (the main session
 * and its in-process subagents), so one instance never reports what another
 * handled or what another's running call may be writing.
 */
/** Start (mtime clock) of every bash/eval/resolve call in flight, by tool call id. */
const callsInFlight = new Map<string, number>();
/** Version of each file (keyed by device and inode) when an edit/write or a check last handled it. */
const handledVersion = new Map<string, string>();
/** Directories outside git too large to sweep: named once, never swept again. */
const unsweepable = new Set<string>();
/** Repository root of each directory, null outside git; absent when unknown or git failed. */
const repoRoots = new Map<string, string | null>();

interface Formatter {
  command: string;
  args?: string[];
}

interface LanguageEntry {
  name: string;
  "file-types"?: (string | { glob: string })[];
  shebangs?: string[];
  formatter?: Formatter;
  "language-servers"?: unknown[];
}

interface LanguageTable {
  /** extension -> language name; later languages win, as in Helix's HashMap. */
  byExtension: Map<string, string>;
  /** glob file-types, matched against the absolute path; the longest glob wins. */
  globs: { glob: Bun.Glob; length: number; language: string }[];
  byShebang: Map<string, string>;
  /** Formatters from the user and workspace files only. */
  formatters: Map<string, Formatter>;
  /** Languages the user/workspace files give a formatter or language servers: the checked ones. */
  checked: Set<string>;
}

/** One formatter run on one text: what came out, or why nothing did. */
type Outcome =
  | { kind: "none" }
  | { kind: "unchanged" }
  | { kind: "formatted"; after: string; name: string; language: string }
  | { kind: "failed"; message: string };

/** A write the `tool_call` handler formatted (or tried to), awaiting its result. */
interface PendingWrite {
  file: string;
  /** The content the model wrote. */
  raw: string;
  /** The text that lands on disk if the write tool writes the input unchanged. */
  landed: string;
  outcome: Outcome;
}

type Formatted = Extract<Outcome, { kind: "formatted" }>;

/** The tool call a hook note belongs to, and whether the hook ran before or after it. */
interface HookCall {
  tool: string;
  toolCallId: string;
  /**
   * The `parentToolCallId` of the call's `tool_result` event: the call whose
   * code made this nested call. Absent for a call the model made directly.
   * Entries copy it; notes never show it.
   */
  parentToolCallId?: string;
  phase: "pre" | "post";
}

/**
 * Where two texts differ: one span from the first changed line to the last
 * (exact, not minimal), at the same 0-based index in both.
 */
interface ChangedSpan {
  start: number;
  removed: string[];
  added: string[];
  /** Line counts of the whole texts. */
  totalBefore: number;
  totalAfter: number;
}

/** The `hook_change` entry of one formatter run that changed a file. */
interface HookChangeEntry {
  hook: "format";
  phase: "pre" | "post";
  tool: string;
  /** The call's own id; for a nested call one no message names (`js-write-<uuid>`, ...). */
  toolCallId: string;
  /**
   * Exactly the `parentToolCallId` of the call's event: the id of the call
   * whose code made this nested call (an `eval` call, ...). The key is absent
   * when the event carries none, as a call the model made directly does.
   */
  parentToolCallId?: string;
  /** Absolute path. */
  file: string;
  formatter: string;
  language: string;
  /** Absent when only the final newline changed. */
  span?: {
    /** 1-based, in both texts. */
    startLine: number;
    removedCount: number;
    addedCount: number;
    /** The changed lines; absent past MAX_CHANGE_ENTRY_CHARS. */
    removed?: string[];
    added?: string[];
  };
}

/** Helix's shebang pattern (helix-core `language_for_shebang`). */
const SHEBANG = /^#!\s*(?:\S*[/\\](?:env\s+(?:-\S+\s+)*)?)?([^\s.\d]+)/;

/**
 * The program a formatter runs, for messages. languages.toml names no home
 * directory: a formatter under it is `/bin/sh -c 'exec "$HOME/…" "$@"' NAME …`
 * (helix/resolve-languages.py), and NAME, sh's $0, is the program's file name.
 */
function formatterName(formatter: Formatter): string {
  const [flag, , name] = formatter.args ?? [];
  return formatter.command === "/bin/sh" && flag === "-c" && name !== undefined
    ? name
    : path.basename(formatter.command);
}

function helixConfigDir(): string {
  const base = process.env.XDG_CONFIG_HOME || path.join(homedir(), ".config");
  return path.join(base, "helix");
}

/** Nearest ancestor holding .git/.svn/.jj/.helix, else `dir` (helix-loader `find_workspace`). */
function findWorkspace(dir: string): string {
  for (let current = dir; ; current = path.dirname(current)) {
    if (
      [".git", ".svn", ".jj", ".helix"].some((marker) =>
        existsSync(path.join(current, marker)),
      )
    )
      return current;
    if (path.dirname(current) === current) return dir;
  }
}

/** Helix's built-in languages.toml: it lives at the root of a Helix source tree, beside runtime/. */
function defaultLanguagesToml(configDir: string): string | undefined {
  const explicit = process.env.HELIX_DEFAULT_LANGUAGES;
  if (explicit) return existsSync(explicit) ? explicit : undefined;
  for (const runtime of [
    process.env.HELIX_RUNTIME,
    path.join(configDir, "runtime"),
  ]) {
    if (!runtime) continue;
    // A linked runtime (~/.config/helix/link-runtime.sh) is a real directory of links into the tree.
    for (const [probe, depth] of [
      [runtime, 1],
      [path.join(runtime, "themes"), 2],
    ] as const) {
      let root: string;
      try {
        root = realpathSync(probe);
      } catch {
        continue;
      }
      for (let i = 0; i < depth; i++) root = path.dirname(root);
      if (
        existsSync(path.join(root, "helix-loader")) &&
        existsSync(path.join(root, "languages.toml"))
      ) {
        return path.join(root, "languages.toml");
      }
    }
  }
  return undefined;
}

/** Record a user/workspace entry's formatter, and its language as checked when it has a formatter or language servers. */
function registerChecks(
  entry: LanguageEntry,
  formatters: Map<string, Formatter>,
  checked: Set<string>,
): void {
  if (entry.formatter) formatters.set(entry.name, entry.formatter);
  if (entry.formatter || (entry["language-servers"]?.length ?? 0) > 0)
    checked.add(entry.name);
}

async function readLanguages(file: string): Promise<LanguageEntry[]> {
  const parsed = Bun.TOML.parse(await Bun.file(file).text()) as {
    language?: LanguageEntry[];
  };
  return parsed.language ?? [];
}

/**
 * Merge like helix-loader `merge_toml_values(_, _, 3)`: a language named again
 * has its keys replaced one level deep and moves to the end of the list.
 */
async function buildTable(
  defaultsFile: string | undefined,
  userFiles: string[],
): Promise<LanguageTable> {
  const languages: LanguageEntry[] = defaultsFile
    ? await readLanguages(defaultsFile)
    : [];
  const formatters = new Map<string, Formatter>();
  const checked = new Set<string>();
  for (const file of userFiles) {
    for (const entry of await readLanguages(file)) {
      const index = languages.findIndex(
        (language) => language.name === entry.name,
      );
      const merged =
        index === -1 ? entry : { ...languages.splice(index, 1)[0], ...entry };
      languages.push(merged);
      registerChecks(entry, formatters, checked);
    }
  }
  const table: LanguageTable = {
    byExtension: new Map(),
    globs: [],
    byShebang: new Map(),
    formatters,
    checked,
  };
  for (const language of languages) {
    for (const fileType of language["file-types"] ?? []) {
      if (typeof fileType === "string") {
        table.byExtension.set(fileType, language.name);
        continue;
      }
      // Helix prefixes `*/` (its `*` crosses `/`); `**/` is the Bun.Glob equivalent.
      const pattern =
        fileType.glob.startsWith("/") || fileType.glob.startsWith("*/")
          ? fileType.glob
          : `**/${fileType.glob}`;
      table.globs.push({
        glob: new Bun.Glob(pattern),
        length: pattern.length,
        language: language.name,
      });
    }
    for (const shebang of language.shebangs ?? [])
      table.byShebang.set(shebang, language.name);
  }
  return table;
}

function languageFor(
  table: LanguageTable,
  absolutePath: string,
  text: string,
): string | undefined {
  let best: { length: number; language: string } | undefined;
  for (const entry of table.globs) {
    if ((!best || entry.length > best.length) && entry.glob.match(absolutePath))
      best = entry;
  }
  if (best) return best.language;
  const extension = path.extname(absolutePath).slice(1);
  const byExtension = extension ? table.byExtension.get(extension) : undefined;
  if (byExtension) return byExtension;
  const interpreter = SHEBANG.exec(text)?.[1];
  return interpreter ? table.byShebang.get(interpreter) : undefined;
}

/** Helix's `%{variable}` expansion for the variables that mean something without a cursor. */
function expandArgs(
  args: string[],
  variables: Record<string, string>,
): string[] {
  return args.map((arg) =>
    arg.replace(
      /%%|%([a-z]*)\{([^}]*)\}/g,
      (whole, kind: string | undefined, name: string | undefined) => {
        if (whole === "%%") return "%";
        const value =
          kind === "" && name !== undefined ? variables[name] : undefined;
        if (value === undefined)
          throw new Error(`cannot expand ${whole} outside the editor`);
        return value;
      },
    ),
  );
}

/** A tool's path argument, absolute: `~` is the home directory (as omp resolves it), else relative to the cwd. */
function absolutePath(file: string, cwd: string): string {
  if (file === "~" || file.startsWith("~/"))
    return path.join(homedir(), file.slice(1));
  return path.resolve(cwd, file);
}

/** `dir`, or its nearest existing ancestor when a write is about to create it. */
function existingDirectory(dir: string): string {
  while (!existsSync(dir)) dir = path.dirname(dir);
  return dir;
}

/** How a path is named to the model: relative inside the cwd, else absolute. */
function shownPath(file: string, cwd: string): string {
  const relative = path.relative(cwd, file);
  return relative.startsWith("..") || path.isAbsolute(relative)
    ? file
    : relative;
}

/** The files a successful edit/write left on disk, absolute. */
function touchedFiles(
  event: {
    toolName: string;
    input: Record<string, unknown>;
    details?: unknown;
  },
  cwd: string,
): string[] {
  const files: string[] = [];
  const details = event.details as
    | {
        path?: string;
        move?: string;
        op?: string;
        resolvedPath?: string;
        perFileResults?: { path: string; op?: string; isError?: boolean }[];
      }
    | undefined;
  if (event.toolName === "edit" && details?.perFileResults) {
    for (const file of details.perFileResults)
      if (!file.isError && file.op !== "delete") files.push(file.path);
  } else if (event.toolName === "edit" && details?.path) {
    if (details.op !== "delete") files.push(details.move ?? details.path);
  } else if (details?.resolvedPath) {
    files.push(details.resolvedPath);
  } else {
    const { path: single, paths } = event.input;
    if (Array.isArray(paths))
      files.push(...paths.filter((p): p is string => typeof p === "string"));
    else if (typeof single === "string") files.push(single);
  }
  // Internal URLs (local://, ...) are agent artifacts, not project files.
  return [
    ...new Set(
      files
        .filter((file) => !file.includes("://"))
        .map((file) => absolutePath(file, cwd)),
    ),
  ];
}

/** Text lines, without the empty piece after a final newline. */
function lines(text: string): string[] {
  const all = text.split("\n");
  if (all.at(-1) === "") all.pop();
  return all;
}

/** Where the formatter changed the text; undefined when only the final newline changed. */
function changedSpan(before: string, after: string): ChangedSpan | undefined {
  const a = lines(before);
  const b = lines(after);
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length - 1;
  let endB = b.length - 1;
  while (endA >= start && endB >= start && a[endA] === b[endB]) {
    endA--;
    endB--;
  }
  if (endA < start && endB < start) return undefined;
  return {
    start,
    removed: a.slice(start, endA + 1),
    added: b.slice(start, endB + 1),
    totalBefore: a.length,
    totalAfter: b.length,
  };
}

/** A changed span in 1-based line numbers of the new text, for the model; undefined for no span. */
function describeSpan(span: ChangedSpan | undefined): string | undefined {
  if (!span) return undefined;
  const first = span.start + 1;
  const lastAdded = span.start + span.added.length;
  const region =
    span.removed.length === 0
      ? `inserted lines ${first}-${lastAdded}`
      : span.added.length === 0
        ? `removed ${span.removed.length} line(s) before line ${first}`
        : `changed lines ${first}-${lastAdded} (were ${first}-${span.start + span.removed.length})`;
  return `${region}; ${span.totalBefore} -> ${span.totalAfter} lines in the file`;
}

/** Whether `texts` hold more than `limit` characters together, stopping as soon as they do. */
function exceeds(texts: string[], limit: number): boolean {
  let total = 0;
  for (const text of texts) {
    total += text.length + 1;
    if (total > limit) return true;
  }
  return false;
}

/** The `hook_change` entry of a formatter run that changed `file`. */
function changeEntry(
  outcome: Formatted,
  span: ChangedSpan | undefined,
  file: string,
  call: HookCall,
): HookChangeEntry {
  const entry: HookChangeEntry = {
    hook: "format",
    phase: call.phase,
    tool: call.tool,
    toolCallId: call.toolCallId,
    ...(call.parentToolCallId === undefined
      ? {}
      : { parentToolCallId: call.parentToolCallId }),
    file,
    formatter: outcome.name,
    language: outcome.language,
  };
  if (!span) return entry;
  const kept = !exceeds(
    [...span.removed, ...span.added],
    MAX_CHANGE_ENTRY_CHARS,
  );
  entry.span = {
    startLine: span.start + 1,
    removedCount: span.removed.length,
    addedCount: span.added.length,
    ...(kept ? { removed: span.removed, added: span.added } : {}),
  };
  return entry;
}

/**
 * The `post` call of a `tool_result` event, with the event's
 * `parentToolCallId` when it carries one. The installed types do not declare
 * that field, so it is read by narrowing the event.
 */
function resultCall(event: { toolName: string; toolCallId: string }): HookCall {
  const call: HookCall = {
    tool: event.toolName,
    toolCallId: event.toolCallId,
    phase: "post",
  };
  if ("parentToolCallId" in event && typeof event.parentToolCallId === "string")
    call.parentToolCallId = event.parentToolCallId;
  return call;
}

/** `value` escaped for a double-quoted XML attribute. */
function attributeValue(value: string): string {
  return value
    .replaceAll("&", "&amp;")
    .replaceAll('"', "&quot;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

/** `body` as one `<hook>` element naming the hook, the call it belongs to, the phase and the file. */
function hookNote(
  hook: "format" | "check",
  call: HookCall,
  body: string,
  file?: string,
): string {
  const attributes: [string, string][] = [
    ["name", hook],
    ["phase", call.phase],
    ["tool", call.tool],
    ["tool-call-id", call.toolCallId],
  ];
  if (file !== undefined) attributes.push(["file", file]);
  const opening = attributes
    .map(([key, value]) => `${key}="${attributeValue(value)}"`)
    .join(" ");
  return `<hook ${opening}>\n${body}\n</hook>`;
}

/** A regular file as a check sees it: identity, version and when it last changed. */
interface FileState {
  file: string;
  /** Device and inode: one key however the file is named. */
  key: string;
  version: string;
  /** mtime or ctime, whichever is later: `cp -p`, `tar x` and `mv` keep the mtime, never the ctime. */
  changedAt: number;
}

/** Paths a check considers, and what it must tell the model about where it could not look. */
interface Candidates {
  files: string[];
  notices: string[];
}

/** A file a check reported, and what formatting it said. */
interface Checked {
  shown: string;
  note?: string;
}

async function fileState(file: string): Promise<FileState | undefined> {
  try {
    const info = await stat(file);
    if (!info.isFile()) return undefined;
    return {
      file,
      key: `${String(info.dev)}:${String(info.ino)}`,
      version: `${String(info.mtimeMs)}:${String(info.ctimeMs)}:${String(info.size)}`,
      changedAt: Math.max(info.mtimeMs, info.ctimeMs),
    };
  } catch {
    return undefined;
  }
}

/** Remember the version `files` have now as handled. */
async function rememberHandled(files: string[]): Promise<void> {
  for (const state of await Promise.all(files.map(fileState)))
    if (state) handledVersion.set(state.key, state.version);
}

/**
 * A git command's stdout and exit status. `--no-optional-locks`: a plain
 * `git status` takes .git/index.lock to refresh the index, and an agent's
 * concurrent `git add` then fails (measured: 52 of 200 without it, 0 with it).
 */
async function git(
  cwd: string,
  args: string[],
): Promise<{ out: string; code: number }> {
  const child = Bun.spawn(["git", "--no-optional-locks", "-C", cwd, ...args], {
    stdout: "pipe",
    stderr: "ignore",
    timeout: GIT_TIMEOUT_MS,
  });
  const [out, code] = await Promise.all([
    new Response(child.stdout).text(),
    child.exited,
  ]);
  return { out, code };
}

/** Repository root of `dir`: a path, null outside git, undefined when git failed (not cached). */
async function repoRoot(dir: string): Promise<string | null | undefined> {
  const known = repoRoots.get(dir);
  if (known !== undefined) return known;
  const { out, code } = await git(dir, ["rev-parse", "--show-toplevel"]);
  const top = out.trim();
  const root =
    code === 0 && top ? top : code === GIT_NOT_A_REPO ? null : undefined;
  if (root !== undefined) repoRoots.set(dir, root);
  return root;
}

/** Add `dir`'s regular files to `files` and its sweepable subdirectories to `pending`; returns its entry count. */
async function listDirectory(
  dir: string,
  pending: string[],
  files: string[],
): Promise<number> {
  let entries: Dirent[];
  try {
    entries = await readdir(dir, { withFileTypes: true });
  } catch {
    return 0;
  }
  for (const entry of entries) {
    const full = path.join(dir, entry.name);
    if (entry.isFile()) files.push(full);
    else if (
      entry.isDirectory() &&
      !entry.name.startsWith(".") &&
      !SWEEP_SKIP.has(entry.name) &&
      !inOmpDir(full)
    )
      pending.push(full);
  }
  return entries.length;
}

/** Every regular file under `root`, or undefined past MAX_SWEEP_ENTRIES entries. */
async function sweep(root: string): Promise<string[] | undefined> {
  const files: string[] = [];
  const pending = [root];
  let visited = 0;
  for (let dir = pending.pop(); dir !== undefined; dir = pending.pop()) {
    visited += await listDirectory(dir, pending, files);
    if (visited > MAX_SWEEP_ENTRIES) return undefined;
  }
  return files;
}

/** A directory outside git, swept unless it proved too large once. */
async function sweepCandidates(dir: string): Promise<Candidates> {
  if (unsweepable.has(dir)) return { files: [], notices: [] };
  const files = await sweep(dir);
  if (files) return { files, notices: [] };
  unsweepable.add(dir);
  return {
    files: [],
    notices: [
      `Check hook: \`${dir}\` is outside git and holds more than ${String(MAX_SWEEP_ENTRIES)} entries, so files changed under it are not found or checked from now on. Run \`lsp diagnostics\` yourself on every source file you change there with bash, eval or resolve.`,
    ],
  };
}

function mergeCandidates(parts: Candidates[]): Candidates {
  return {
    files: [...new Set(parts.flatMap((part) => part.files))],
    notices: parts.flatMap((part) => part.notices),
  };
}

/** Git's modified, added and untracked paths of the repository at `top`; an untracked directory (a nested repository) is swept. */
async function gitCandidates(top: string): Promise<Candidates> {
  const { out, code } = await git(top, [
    "status",
    "--porcelain=v1",
    "-z",
    "--untracked-files=all",
    "--no-renames",
  ]);
  if (code !== 0)
    return {
      files: [],
      notices: [
        `Check hook: \`git status\` failed in \`${top}\` (exit ${String(code)}), so files changed there were not found or checked. Run \`lsp diagnostics\` yourself on every source file the call changed.`,
      ],
    };
  // Porcelain paths are relative to the repository root: "XY path\0".
  const paths = out
    .split("\0")
    .filter((entry) => entry.length > 3)
    .map((entry) => entry.slice(3));
  const nested = await Promise.all(
    paths
      .filter((entry) => entry.endsWith("/"))
      .map((entry) => sweepCandidates(path.join(top, entry))),
  );
  const files = paths
    .filter((entry) => !entry.endsWith("/"))
    .map((entry) => path.join(top, entry));
  return mergeCandidates([{ files, notices: [] }, ...nested]);
}

/** Candidate paths under `dirs`: each repository once, each directory outside git swept. */
async function collectCandidates(dirs: string[]): Promise<Candidates> {
  const roots = await Promise.all(dirs.map(repoRoot));
  const tops = new Set<string>();
  const plain: string[] = [];
  const notices: string[] = [];
  dirs.forEach((dir, index) => {
    const root = roots[index];
    if (root) tops.add(root);
    else if (root === null) plain.push(dir);
    else
      notices.push(
        `Check hook: git failed in \`${dir}\`, so files changed there were not found or checked. Run \`lsp diagnostics\` yourself on every source file the call changed.`,
      );
  });
  const parts = await Promise.all([
    ...[...tops].map(gitCandidates),
    ...plain.map(sweepCandidates),
  ]);
  return mergeCandidates([{ files: [], notices }, ...parts]);
}

/** The command or code a bash/eval call ran. */
function callText(input: Record<string, unknown>): string {
  const { command, code } = input;
  if (typeof command === "string") return command;
  return typeof code === "string" ? code : "";
}

/** The directories a call may have written in: the cwd and a leading `cd` target. */
function callDirs(input: Record<string, unknown>, cwd: string): string[] {
  const cd = LEADING_CD.exec(callText(input));
  const target = cd?.[1] ?? cd?.[2] ?? cd?.[3];
  return target ? [...new Set([cwd, absolutePath(target, cwd)])] : [cwd];
}

/**
 * The files a call changed: changed since it started, before any other call
 * still running started (that call reports them when it ends), not at a
 * version already handled, one path per file, sorted.
 */
function pickChanged(states: FileState[], since: number): string[] {
  const cutoff = Math.min(Infinity, ...callsInFlight.values());
  const seen = new Set<string>();
  const changed: string[] = [];
  for (const state of states) {
    if (state.changedAt < since || state.changedAt >= cutoff) continue;
    if (handledVersion.get(state.key) === state.version) continue;
    if (seen.has(state.key)) continue;
    seen.add(state.key);
    changed.push(state.file);
  }
  return changed.sort();
}

/** The paths of `files` as the model sees them, quoted and joined. */
function namesOf(files: string[]): string {
  return files.map((file) => `\`${file}\``).join(", ");
}

/** What the model is told about the source files a call changed and the files no check reached. */
function reportLines(
  tool: string,
  checked: Checked[],
  skipped: string[],
  rewrite: boolean,
): string[] {
  const lines: string[] = [];
  if (checked.length > 0) {
    lines.push(
      `Check hook: this \`${tool}\` call changed source files outside the edit and write tools, so no TTSR rule and no diagnostics-on-edit ran on them: ${namesOf(checked.map((file) => file.shown))}.`,
    );
    if (!rewrite)
      lines.push(
        "They were not reformatted: the call ran a git command that puts existing content back.",
      );
    lines.push(
      `Run \`lsp diagnostics\` on each of these files now and fix what it reports; re-read a file before you edit it.${ADVISED_WRITERS.has(tool) ? " Create and change source files with the edit and write tools (inside eval: `await tool.write(...)` / `await tool.edit(...)`)." : ""}`,
    );
  }
  if (skipped.length > 0)
    lines.push(
      `Check hook: ${String(skipped.length)} more files this \`${tool}\` call changed were not checked (at most ${String(MAX_CHANGED_FILES)} files and ${String(CHECK_DEADLINE_MS / 1000)} s per call): ${namesOf(skipped)}. Run \`lsp diagnostics\` on the source files among them.`,
    );
  return lines;
}

/** Whether `file` is in a language the user's tools check (one with a formatter or language servers). */
function isCheckedSource(
  table: LanguageTable,
  file: string,
  text: string,
): boolean {
  const language = languageFor(table, file, text);
  return language !== undefined && table.checked.has(language);
}

/** UTF-8 file content with its byte order mark, if any, kept as U+FEFF. */
async function readText(file: string): Promise<string> {
  return new TextDecoder("utf-8", { ignoreBOM: true }).decode(
    await Bun.file(file).arrayBuffer(),
  );
}

export default function formatHook(pi: ExtensionAPI): void {
  let cache: { key: string; table: Promise<LanguageTable> } | undefined;
  const warnedMissing = new Set<string>();
  const pendingWrites = new Map<string, PendingWrite>();
  /** This instance's bash/eval/resolve calls in `callsInFlight`, dropped at agent_end. */
  const ownCalls = new Set<string>();

  function languageTable(cwd: string): Promise<LanguageTable> {
    const configDir = helixConfigDir();
    const defaultsFile = defaultLanguagesToml(configDir);
    const userFiles = [
      path.join(configDir, "languages.toml"),
      path.join(findWorkspace(cwd), ".helix", "languages.toml"),
    ].filter(
      (file, index, all) => existsSync(file) && all.indexOf(file) === index,
    );
    // Re-read whenever a file is added, removed or saved, so Helix's file stays the only source.
    const key = [defaultsFile ?? "", ...userFiles]
      .map((file) => (file ? `${file}@${statSync(file).mtimeMs}` : ""))
      .join("|");
    if (cache?.key !== key)
      cache = { key, table: buildTable(defaultsFile, userFiles) };
    return cache.table;
  }

  /** Run `file`'s formatter on `text`, the file's content as it is or is about to be. */
  async function format(
    file: string,
    text: string,
    cwd: string,
    table: LanguageTable,
  ): Promise<Outcome> {
    const language = languageFor(table, file, text);
    const formatter = language ? table.formatters.get(language) : undefined;
    if (!language || !formatter) return { kind: "none" };

    const executable = Bun.which(formatter.command);
    if (!executable) {
      if (!warnedMissing.has(formatter.command)) {
        warnedMissing.add(formatter.command);
        pi.logger.warn(
          "format hook: formatter not found, files left unformatted",
          { command: formatter.command, language },
        );
      }
      return { kind: "none" };
    }
    const name = formatterName(formatter);
    const shown = shownPath(file, cwd);
    const failed = (why: string): Outcome => ({
      kind: "failed",
      message:
        `Format hook: ${name} (the ${language} formatter in Helix's languages.toml) failed on \`${shown}\`: ${why}\n` +
        `The file was left exactly as you wrote it. Fix what the formatter reports; do not work around the formatter.`,
    });

    const bom = text.startsWith(BOM) ? BOM : "";
    const before = text.slice(bom.length);
    let args: string[];
    try {
      args = expandArgs(formatter.args ?? [], {
        // Helix's %{buffer_name}: relative to the editor's (here: the session's) cwd when inside
        // it. Outside it Helix folds the home dir to `~`, which no formatter expands.
        buffer_name: shown,
        file_path_absolute: file,
        language,
        line_ending: before.includes("\r\n") ? "\r\n" : "\n",
        current_working_directory: cwd,
        workspace_directory: findWorkspace(cwd),
      });
    } catch (error) {
      return failed(error instanceof Error ? error.message : String(error));
    }

    const timeout = Math.min(
      FORMAT_TIMEOUT_MS.max,
      FORMAT_TIMEOUT_MS.base + FORMAT_TIMEOUT_MS.perLine * lines(before).length,
    );
    const child = Bun.spawn([executable, ...args], {
      cwd: existingDirectory(path.dirname(file)),
      stdin: new TextEncoder().encode(before),
      stdout: "pipe",
      stderr: "pipe",
      timeout,
    });
    const [after, stderr, exitCode] = await Promise.all([
      new Response(child.stdout).text(),
      new Response(child.stderr).text(),
      child.exited,
    ]);
    if (child.signalCode)
      return failed(
        `killed by ${child.signalCode} (limit ${timeout / 1000} s)`,
      );
    if (exitCode !== 0) {
      const tail = stderr.trim().split("\n").slice(0, STDERR_LINES).join("\n");
      return failed(`exit ${exitCode}${tail ? `\n${tail}` : ""}`);
    }
    if (after === before) return { kind: "unchanged" };
    if (after.trim() === "" && before.trim() !== "")
      return failed("it printed nothing");
    return { kind: "formatted", after: bom + after, name, language };
  }

  /** Append the `hook_change` entry of a formatter run that changed `file`; returns the changed span. */
  function recordChange(
    outcome: Formatted,
    before: string,
    file: string,
    call: HookCall,
  ): ChangedSpan | undefined {
    const span = changedSpan(before, outcome.after);
    pi.appendEntry<HookChangeEntry>(
      HOOK_CHANGE_ENTRY,
      changeEntry(outcome, span, file, call),
    );
    return span;
  }

  /**
   * What the model is told about a formatted file: a write formatted before it
   * landed ("before-write"), or a write/edit formatted after it landed.
   */
  function formattedNote(
    outcome: Formatted,
    span: ChangedSpan | undefined,
    shown: string,
    when: "before-write" | "write" | "edit",
  ): string {
    const region = describeSpan(span);
    const what = `Format hook: ${outcome.name} (the ${outcome.language} formatter in Helix's languages.toml)`;
    if (when === "before-write") {
      return (
        `${what} formatted your write of \`${shown}\` before it landed and replaced that call's content with ` +
        `its output (${region ?? "only the final newline changed"}). This is expected, not a mistake of yours: do not ` +
        `write the file again to undo it. The file, the write's diagnostics and its tag describe the formatted text.`
      );
    }
    return (
      `${what} reformatted \`${shown}\` after your ${when}: ${region ?? "only the final newline changed"}. ` +
      `${region ? `The line numbers, hashline tag and diagnostics in that ${when}'s result describe` : `The hashline tag in that ${when}'s result describes`} the ` +
      `unformatted text, and so do late LSP diagnostics for \`${shown}\` that arrive before your next edit of it ` +
      `(\`lsp diagnostics\` on the file reports current positions): re-read \`${shown}\` before you edit it again.`
    );
  }

  /**
   * Format `before`, the file's content on disk, and rewrite the file when the
   * formatter changed it. Undefined when something else wrote the file meanwhile:
   * its content wins over a stale format.
   */
  async function formatText(
    file: string,
    before: string,
    cwd: string,
    table: LanguageTable,
  ): Promise<Outcome | undefined> {
    const outcome = await format(file, before, cwd, table);
    if (outcome.kind !== "formatted") return outcome;
    if ((await readText(file)) !== before) return undefined;
    await Bun.write(file, outcome.after);
    return outcome;
  }

  /** Format a file an edit or write `call` landed on disk; rewrite it when the formatter changed it. */
  async function formatOnDisk(
    file: string,
    cwd: string,
    table: LanguageTable,
    call: HookCall,
  ): Promise<string | undefined> {
    let before: string;
    try {
      before = await readText(file);
    } catch {
      return undefined;
    }
    const shown = shownPath(file, cwd);
    const outcome = await formatText(file, before, cwd, table);
    if (outcome?.kind === "failed")
      return hookNote("format", call, outcome.message, shown);
    if (outcome?.kind !== "formatted") return undefined;
    const span = recordChange(outcome, before, file, call);
    const when = call.tool === "write" ? "write" : "edit";
    return hookNote(
      "format",
      call,
      formattedNote(outcome, span, shown, when),
      shown,
    );
  }

  /**
   * One file a bash/eval/resolve call changed: undefined unless it is source
   * the user's tools check (a language with a formatter or language servers,
   * not a lockfile); else its shown path and what formatting it said.
   */
  async function checkChanged(
    file: string,
    cwd: string,
    table: LanguageTable,
    rewrite: boolean,
    call: HookCall,
  ): Promise<Checked | undefined> {
    if (LOCKFILES.has(path.basename(file))) return undefined;
    let before: string;
    try {
      before = await readText(file);
    } catch {
      return undefined;
    }
    if (!isCheckedSource(table, file, before)) return undefined;
    const shown = shownPath(file, cwd);
    if (!rewrite) return { shown };
    const outcome = await formatText(file, before, cwd, table);
    if (outcome?.kind === "failed") return { shown, note: outcome.message };
    if (outcome?.kind !== "formatted") return { shown };
    const region = describeSpan(recordChange(outcome, before, file, call));
    return {
      shown,
      note: `Format hook: ${outcome.name} (the ${outcome.language} formatter in Helix's languages.toml) reformatted \`${shown}\` (${region ?? "only the final newline changed"}).`,
    };
  }

  /** Check `files` FORMAT_POOL at a time until the deadline; the files past it come back unchecked. */
  async function checkFiles(
    files: string[],
    cwd: string,
    table: LanguageTable,
    rewrite: boolean,
    call: HookCall,
  ): Promise<{ checked: Checked[]; unchecked: string[] }> {
    const deadline = Date.now() + CHECK_DEADLINE_MS;
    const checked: Checked[] = [];
    for (let start = 0; start < files.length; start += FORMAT_POOL) {
      if (Date.now() > deadline)
        return { checked, unchecked: files.slice(start) };
      const batch = await Promise.all(
        files
          .slice(start, start + FORMAT_POOL)
          .map((file) => checkChanged(file, cwd, table, rewrite, call)),
      );
      for (const result of batch) if (result) checked.push(result);
    }
    return { checked, unchecked: [] };
  }

  /**
   * What the model is told about the files a bash/eval/resolve call changed,
   * if anything: one check note, then one format note per file formatted.
   */
  async function unnamedWriteNote(
    call: HookCall,
    input: Record<string, unknown>,
    since: number,
    cwd: string,
  ): Promise<string | undefined> {
    const { files, notices } = await collectCandidates(callDirs(input, cwd));
    const states = await Promise.all(
      files.filter((file) => !inOmpDir(file)).map(fileState),
    );
    const changed = pickChanged(
      states.filter((state) => state !== undefined),
      since,
    );
    const lines = [...notices];
    const formatNotes: string[] = [];
    if (changed.length > 0) {
      const rewrite = !RESTORING_GIT.test(callText(input));
      const capped = changed.slice(0, MAX_CHANGED_FILES);
      const { checked, unchecked } = await checkFiles(
        capped,
        cwd,
        await languageTable(cwd),
        rewrite,
        call,
      );
      await rememberHandled(capped.filter((file) => !unchecked.includes(file)));
      const skipped = [...unchecked, ...changed.slice(MAX_CHANGED_FILES)].map(
        (file) => shownPath(file, cwd),
      );
      lines.push(...reportLines(call.tool, checked, skipped, rewrite));
      for (const file of checked)
        if (file.note)
          formatNotes.push(hookNote("format", call, file.note, file.shown));
    }
    const notes =
      lines.length > 0
        ? [hookNote("check", call, lines.join("\n")), ...formatNotes]
        : formatNotes;
    return notes.length > 0 ? notes.join("\n") : undefined;
  }

  pi.on("tool_call", async (event, ctx) => {
    if (UNNAMED_WRITERS.has(event.toolName)) {
      callsInFlight.set(event.toolCallId, await mtimeClockNow());
      ownCalls.add(event.toolCallId);
      return;
    }
    if (event.toolName !== "write") return;
    const { path: target, content } = event.input;
    if (
      typeof target !== "string" ||
      typeof content !== "string" ||
      target.includes("://")
    )
      return;
    const file = absolutePath(target, ctx.cwd);
    try {
      const outcome = await format(
        file,
        content,
        ctx.cwd,
        await languageTable(ctx.cwd),
      );
      if (outcome.kind === "none") return;
      if (outcome.kind !== "formatted") {
        pendingWrites.set(event.toolCallId, {
          file,
          raw: content,
          landed: content,
          outcome,
        });
        return;
      }
      pendingWrites.set(event.toolCallId, {
        file,
        raw: content,
        landed: outcome.after,
        outcome,
      });
      return { input: { ...event.input, content: outcome.after } };
    } catch (error) {
      // Never block the write: it is formatted after it lands instead.
      pi.logger.warn("format hook: formatting a write's content failed", {
        file,
        error: String(error),
      });
      return;
    }
  });

  // A write or call another handler blocked gets no tool_result.
  pi.on("agent_end", () => {
    pendingWrites.clear();
    for (const id of ownCalls) callsInFlight.delete(id);
    ownCalls.clear();
    handledVersion.clear();
  });

  pi.on("tool_result", async (event, ctx) => {
    if (UNNAMED_WRITERS.has(event.toolName)) {
      const since = callsInFlight.get(event.toolCallId);
      callsInFlight.delete(event.toolCallId);
      ownCalls.delete(event.toolCallId);
      if (since === undefined) return;
      const call = resultCall(event);
      try {
        // A failed command may still have written files: check either way.
        const additionalContext = await unnamedWriteNote(
          call,
          event.input,
          since,
          ctx.cwd,
        );
        return additionalContext ? { additionalContext } : undefined;
      } catch (error) {
        pi.logger.warn("format hook: checking files a call changed failed", {
          tool: event.toolName,
          error: String(error),
        });
        return {
          additionalContext: hookNote(
            "check",
            call,
            `Check hook: finding the files this \`${event.toolName}\` call changed failed (${String(error)}). Run \`lsp diagnostics\` yourself on every source file it changed.`,
          ),
        };
      }
    }
    if (event.toolName !== "edit" && event.toolName !== "write") return;
    const pending = pendingWrites.get(event.toolCallId);
    pendingWrites.delete(event.toolCallId);
    if (event.isError) return;
    const call = resultCall(event);
    const files = touchedFiles(event, ctx.cwd);
    if (files.length === 0) return;
    const table = await languageTable(ctx.cwd);
    const notes = await Promise.all(
      files.map(async (file) => {
        // A write formatted before it landed: report that unless the write tool changed the text
        // (hashline prefixes stripped, ...), which is formatted as it landed instead.
        if (
          pending?.file === file &&
          (await readText(file).catch(() => undefined)) === pending.landed
        ) {
          const { outcome } = pending;
          const before: HookCall = { ...call, phase: "pre" };
          const shown = shownPath(file, ctx.cwd);
          if (outcome.kind === "failed")
            return hookNote("format", before, outcome.message, shown);
          if (outcome.kind !== "formatted") return undefined;
          const span = recordChange(outcome, pending.raw, file, before);
          return hookNote(
            "format",
            before,
            formattedNote(outcome, span, shown, "before-write"),
            shown,
          );
        }
        return formatOnDisk(file, ctx.cwd, table, call);
      }),
    );
    // Checked here: a pending or later bash/eval/ast_edit call does not report these files again.
    await rememberHandled(files);
    const additionalContext = notes.filter(Boolean).join("\n");
    return additionalContext ? { additionalContext } : undefined;
  });
}
