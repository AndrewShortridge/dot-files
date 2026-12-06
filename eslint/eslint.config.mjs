// User-level ESLint flat config: the default for JavaScript and TypeScript
// files whose project has no ESLint config of its own. A project's
// eslint.config.* (or legacy .eslintrc*) always wins: the editors pass this
// file to ESLint only when none is found above the linted file
// (~/.config/helix/servers/eslint-fallback-config.py).
//
// Run: ~/.config/eslint/node_modules/.bin/eslint --config ~/.config/eslint/eslint.config.mjs FILE
// Install/update the packages it imports: npm install --prefix ~/.config/eslint
//
// One job per tool (~/.config/helix/languages.toml "Strict checking"):
//   tsc (typescript-language-server) -> type errors, undefined names, syntax
//                                       errors, deprecated APIs, unreachable code
//   ESLint (this file)               -> lint: eslint:recommended plus
//                                       typescript-eslint strict, type-aware
//                                       (strict-type-checked) in a TypeScript
//                                       file its tsconfig.json includes
//   Prettier                         -> layout; every ESLint rule that
//                                       touches layout is off (last entry)
// typescript-eslint's eslint-recommended override (part of both strict sets)
// switches off the core rules tsc already reports in TypeScript files
// (no-undef, no-redeclare, getter-return, ...); the same override applies to a
// JavaScript file tsc type-checks (checkJs, or the file's own check pragma).

import { existsSync, readFileSync, statSync } from "node:fs";
import path from "node:path";

import js from "@eslint/js";
import prettier from "eslint-config-prettier/flat";
import { defineConfig } from "eslint/config";
import globals from "globals";
import ts from "typescript";
import tseslint from "typescript-eslint";

const TYPESCRIPT = /\.(?:ts|tsx|mts|cts)$/u;
// Helix's javascript and jsx file types (~/.config/helix/languages.toml).
const JAVASCRIPT_EXTENSIONS = [
  "js",
  "jsx",
  "mjs",
  "cjs",
  "es6",
  "pac",
  "rules",
];
const JAVASCRIPT_NAMES = ["jakefile", ".node_repl_history"];
const JAVASCRIPT_FILES = [
  ...JAVASCRIPT_EXTENSIONS.map((extension) => `**/*.${extension}`),
  ...JAVASCRIPT_NAMES.map((name) => `**/${name}`),
];

/**
 * @param {string} filePath
 * @returns {boolean}
 */
const isJavaScript = (filePath) =>
  JAVASCRIPT_EXTENSIONS.includes(path.extname(filePath).slice(1)) ||
  JAVASCRIPT_NAMES.includes(path.basename(filePath));

/**
 * The tsconfig.json or jsconfig.json tsserver opens a file in the directory
 * with: the first found going up, tsconfig.json before jsconfig.json.
 * @param {string} directory
 * @returns {string | undefined}
 */
function nearestTsconfig(directory) {
  for (const name of ["tsconfig.json", "jsconfig.json"]) {
    const candidate = path.join(directory, name);
    if (existsSync(candidate)) {
      return candidate;
    }
  }
  const parent = path.dirname(directory);
  return parent === directory ? undefined : nearestTsconfig(parent);
}

/** @type {Map<string, {mtimeMs: number, project: ts.ParsedCommandLine, files: Set<string>}>} */
const parsedTsconfigs = new Map();

/**
 * `configPath` parsed as tsserver parses it (a jsconfig.json implies
 * allowJs), or undefined when it is not valid JSON. Cached, and read again
 * when it changed or does not list `filePath`, which may have been created
 * since.
 * @param {string} configPath
 * @param {string} filePath
 * @returns {{project: ts.ParsedCommandLine, files: Set<string>} | undefined}
 */
function parseTsconfig(configPath, filePath) {
  const { mtimeMs } = statSync(configPath);
  const cached = parsedTsconfigs.get(configPath);
  if (cached?.mtimeMs === mtimeMs && cached.files.has(filePath)) {
    return cached;
  }
  const { config, error } = ts.readConfigFile(configPath, ts.sys.readFile);
  if (error) {
    return undefined;
  }
  const project = ts.parseJsonConfigFileContent(
    config,
    ts.sys,
    path.dirname(configPath),
    path.basename(configPath) === "jsconfig.json"
      ? { allowJs: true }
      : undefined,
    configPath,
  );
  const parsed = { mtimeMs, project, files: new Set(project.fileNames) };
  parsedTsconfigs.set(configPath, parsed);
  return parsed;
}

/**
 * The project of `configPath` or of one it references that includes
 * `filePath`, as tsserver finds a file's project.
 * @param {string} configPath
 * @param {string} filePath
 * @param {Set<string>} seen
 * @returns {ts.ParsedCommandLine | undefined}
 */
function projectIncluding(configPath, filePath, seen) {
  seen.add(configPath);
  const parsed = parseTsconfig(configPath, filePath);
  if (parsed === undefined || parsed.files.has(filePath)) {
    return parsed?.project;
  }
  for (const reference of parsed.project.projectReferences ?? []) {
    const referenced = ts.resolveProjectReferencePath(reference);
    if (!seen.has(referenced) && existsSync(referenced)) {
      const project = projectIncluding(referenced, filePath, seen);
      if (project !== undefined) {
        return project;
      }
    }
  }
  return undefined;
}

/**
 * The TypeScript project of `filePath`: its nearest tsconfig.json or
 * jsconfig.json, when that includes it. A file outside it (scripts, generated
 * code, tool configs left out of `include`) has none: tsserver checks it in
 * an inferred project, and typescript-eslint's project service cannot.
 * @param {string} filePath
 * @returns {ts.ParsedCommandLine | undefined}
 */
function projectOf(filePath) {
  const configPath = nearestTsconfig(path.dirname(filePath));
  return configPath === undefined
    ? undefined
    : projectIncluding(configPath, filePath, new Set());
}

/**
 * A TypeScript file its tsconfig.json includes: linted with type information.
 * @param {string} filePath
 * @returns {boolean}
 */
const isTypedFile = (filePath) =>
  TYPESCRIPT.test(filePath) && projectOf(filePath) !== undefined;

/** @type {Map<string, {mtimeMs: number, checks: boolean | undefined}>} */
const checkPragmas = new Map();

/**
 * The file's own check pragma as tsc reads it: true for ts-check, false for
 * ts-nocheck, the last of its leading comments winning; undefined when it has
 * none or is not saved yet. Only the leading comments are parsed; cached by
 * modification time.
 * @param {string} filePath
 * @returns {boolean | undefined}
 */
function checkPragma(filePath) {
  const stat = statSync(filePath, { throwIfNoEntry: false });
  if (stat === undefined) {
    return undefined;
  }
  const cached = checkPragmas.get(filePath);
  if (cached?.mtimeMs === stat.mtimeMs) {
    return cached.checks;
  }
  const text = readFileSync(filePath, "utf8");
  const comments = ts.getLeadingCommentRanges(text, 0) ?? [];
  const header = ts.createSourceFile(
    filePath,
    text.slice(0, comments.at(-1)?.end ?? 0),
    ts.ScriptTarget.Latest,
    false,
    ts.ScriptKind.JS,
  );
  const checks = header.checkJsDirective?.enabled;
  checkPragmas.set(filePath, { mtimeMs: stat.mtimeMs, checks });
  return checks;
}

/**
 * A JavaScript file tsc type-checks: its check pragma says so, else its
 * project includes it with checkJs.
 * @param {string} filePath
 * @returns {boolean}
 */
const isCheckedJavaScript = (filePath) =>
  isJavaScript(filePath) &&
  (checkPragma(filePath) ?? projectOf(filePath)?.options.checkJs === true);

/**
 * Editor-only (eslint-fallback-config.py adds it as overrideConfig): drops
 * ESLint's "Parsing error" for a syntax error, which typescript-language-server
 * reports too, with every other syntax error of the file. A parse failure with
 * no position (a configuration error) stays: ESLint did not lint the file.
 * @type {import("eslint").Linter.Processor}
 */
const withoutSyntaxErrors = {
  meta: { name: "without-syntax-errors" },
  preprocess: (text) => [text],
  postprocess: ([messages = []]) =>
    messages.filter(
      (message) => !(message.fatal && message.line !== undefined),
    ),
  supportsAutofix: true,
};

export default defineConfig([
  js.configs.recommended,
  {
    languageOptions: {
      globals: { ...globals.browser, ...globals.node },
    },
    plugins: {
      editor: { processors: { "without-syntax-errors": withoutSyntaxErrors } },
    },
  },
  tseslint.configs.strict,
  {
    rules: {
      // Unused `private` members as well as #private ones (the core rule);
      // tsc's 6133/6138 for them are in languages.toml's ignoredCodes.
      "no-unused-private-class-members": "off",
      "@typescript-eslint/no-unused-private-class-members": "error",
    },
  },
  {
    files: JAVASCRIPT_FILES,
    rules: {
      // tsc reports unreachable code (7027) in every JavaScript file too.
      "no-unreachable": "off",
    },
  },
  {
    files: [isCheckedJavaScript],
    rules: tseslint.configs.eslintRecommended.rules,
  },
  {
    files: [isTypedFile],
    extends: [tseslint.configs.strictTypeChecked],
    languageOptions: {
      parserOptions: {
        projectService: true,
      },
    },
    rules: {
      // tsc reports a deprecated API (6385/6387) in every file, typed or not.
      "@typescript-eslint/no-deprecated": "off",
      // Numbers print the same in every template literal; 133 of the 134
      // findings of this rule were `${count}` (Outread-Clone).
      "@typescript-eslint/restrict-template-expressions": [
        "error",
        { allowNumber: true },
      ],
      // `onClick={() => setOpen(false)}`: bracing the callback body changes
      // nothing; 83 of 87 findings. Still reported in a `return` statement.
      "@typescript-eslint/no-confusing-void-expression": [
        "error",
        { ignoreArrowShorthand: true },
      ],
    },
  },
  prettier,
]);
