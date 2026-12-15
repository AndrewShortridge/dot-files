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
 * Install: omp/link.sh links this file into ~/.omp/agent/hooks/post/.
 * Try it: in a scratch project, `mkdir -p .omp/hooks/post && ln -s <this file>
 * .omp/hooks/post/`, then `omp -p "write a.py with: x=[1,2 ,3]"`.
 */
import { existsSync, realpathSync, statSync } from "node:fs";
import { homedir } from "node:os";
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

interface Formatter {
  command: string;
  args?: string[];
}

interface LanguageEntry {
  name: string;
  "file-types"?: (string | { glob: string })[];
  shebangs?: string[];
  formatter?: Formatter;
}

interface LanguageTable {
  /** extension -> language name; later languages win, as in Helix's HashMap. */
  byExtension: Map<string, string>;
  /** glob file-types, matched against the absolute path; the longest glob wins. */
  globs: { glob: Bun.Glob; length: number; language: string }[];
  byShebang: Map<string, string>;
  /** Formatters from the user and workspace files only. */
  formatters: Map<string, Formatter>;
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
  for (const file of userFiles) {
    for (const entry of await readLanguages(file)) {
      const index = languages.findIndex(
        (language) => language.name === entry.name,
      );
      const merged =
        index === -1 ? entry : { ...languages.splice(index, 1)[0], ...entry };
      languages.push(merged);
      if (entry.formatter) formatters.set(entry.name, entry.formatter);
    }
  }
  const table: LanguageTable = {
    byExtension: new Map(),
    globs: [],
    byShebang: new Map(),
    formatters,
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

/**
 * Where the formatter changed the text, in 1-based line numbers of the new
 * text; undefined when only the final newline changed.
 */
function changedRegion(before: string, after: string): string | undefined {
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
  const region =
    endA < start
      ? `inserted lines ${start + 1}-${endB + 1}`
      : endB < start
        ? `removed ${endA - start + 1} line(s) before line ${start + 1}`
        : `changed lines ${start + 1}-${endB + 1} (were ${start + 1}-${endA + 1})`;
  return `${region}; ${a.length} -> ${b.length} lines in the file`;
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

  /**
   * What the model is told about a formatted file: a write formatted before it
   * landed ("before-write"), or a write/edit formatted after it landed.
   */
  function formattedNote(
    outcome: Outcome & { kind: "formatted" },
    before: string,
    file: string,
    cwd: string,
    when: "before-write" | "write" | "edit",
  ): string {
    const shown = shownPath(file, cwd);
    const region = changedRegion(before, outcome.after);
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

  /** Format a file as it landed on disk; rewrite it when the formatter changed it. */
  async function formatOnDisk(
    file: string,
    cwd: string,
    table: LanguageTable,
    tool: "write" | "edit",
  ): Promise<string | undefined> {
    let before: string;
    try {
      before = await readText(file);
    } catch {
      return undefined;
    }
    const outcome = await format(file, before, cwd, table);
    if (outcome.kind === "failed") return outcome.message;
    if (outcome.kind !== "formatted") return undefined;
    // Something else wrote the file meanwhile: its content wins over a stale format.
    if ((await readText(file)) !== before) return undefined;
    await Bun.write(file, outcome.after);
    return formattedNote(outcome, before, file, cwd, tool);
  }

  pi.on("tool_call", async (event, ctx) => {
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

  // A write another handler blocked gets no tool_result.
  pi.on("agent_end", () => {
    pendingWrites.clear();
  });

  pi.on("tool_result", async (event, ctx) => {
    if (event.toolName !== "edit" && event.toolName !== "write") return;
    const pending = pendingWrites.get(event.toolCallId);
    pendingWrites.delete(event.toolCallId);
    if (event.isError) return;
    const tool = event.toolName;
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
          if (outcome.kind === "failed") return outcome.message;
          if (outcome.kind !== "formatted") return undefined;
          return formattedNote(
            outcome,
            pending.raw,
            file,
            ctx.cwd,
            "before-write",
          );
        }
        return formatOnDisk(file, ctx.cwd, table, tool);
      }),
    );
    const additionalContext = notes.filter(Boolean).join("\n");
    return additionalContext ? { additionalContext } : undefined;
  });
}
