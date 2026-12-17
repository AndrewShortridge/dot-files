-- Spec for the server declarations in lua/andrew/plugins/lsp/lspconfig.lua.
--
-- Pins these fixes, each invisible when it regresses:
--
-- 1. ctags_lsp serves C/C++ ONLY. Fortran was added on 2026-09-06 and reverted
--    the same day: ctags-lsp scopes results to the current file, so it could not
--    do the ISO_C_BINDING interop job it was added for, and everything it DID
--    contribute duplicated fortls -- both answered documentTextSymbol with the
--    same names, so <leader>ss listed every subroutine twice. A duplicate-symbol
--    regression looks like a picker quirk, not a config error, so it is worth a
--    test.
--
-- 2. fortls is configured by CLI FLAGS, never init_options. fortls 3.2.2 does
--    not read initializationOptions at all, so an init_options table there is
--    silently discarded -- which is how enable_code_actions went missing and
--    <leader>ca was a dead key in Fortran buffers for as long as it existed.
--
-- 3. Servers with an explicit cmd are enabled only when that binary resolved.
--    Enabling a missing one is silent: nvim spawns it, the client dies, and the
--    only trace is :LspLog. That is how lua_ls was dead while mason had it
--    installed the whole time.
--
-- 4. basedpyright serves diagnostics and code actions ONLY. ty answers hover,
--    completion and goto in Python; a basedpyright that still advertised them
--    gave two hovers, two completion lists and two sets of definitions.
--
-- 5. The Python servers carry the same settings as Helix's
--    (~/.config/helix/languages.toml). The two editors are meant to report
--    the same diagnostics; a rule changed in one file only would not show
--    until the same file was opened in both.
--
-- 6. The Fortran servers split the work the same way and carry Helix's
--    settings: fortls keeps only the diagnostic nothing else reports
--    (Helix: servers/lsp-diagnostic-filter.py), fortitude has Helix's rule
--    set and keyword case (S233, lowercase, the house style), and the
--    in-process server checks Helix's naming convention.
--
-- 7. Fortran compiler diagnostics come from Helix's own fortran-compiler
--    server, started with Helix's command and initializationOptions (the
--    compiler list and the gnu/intel strictness flags), and from nothing else:
--    nvim-lint has no Fortran linter, so no compiler warning arrives twice.
--    fprettify runs with Helix's formatter arguments, and Fortran is formatted
--    on save exactly when Helix formats it on save (it does not). Fixed form
--    (.f .for .ftn .f77) gets neither fortitude nor fprettify, as in Helix's
--    fortran-fixed language.
--
-- 8. Shell, C/C++, TypeScript/JavaScript, Lua and Rust run Helix's tools with
--    Helix's commands and settings: bash-language-server (ShellCheck + shfmt),
--    clangd --clang-tidy, typescript-language-server, ESLint behind Helix's
--    fallback-config proxy, lua-language-server + luacheck (nvim-lint, Helix's
--    flags, E011 dropped), rust-analyzer with Helix's clippy::pedantic check
--    script and indexing settings. nvim-lint lints nothing a language server
--    lints, every formatter is Helix's command and arguments, and every
--    language is formatted on save exactly when Helix formats it on save.
--
-- Drives the REAL spec's config() with vim.lsp.config / vim.lsp.enable replaced
-- by capturing stubs, so the assertions are on what the config actually declares
-- rather than on file text.
--
-- Discriminating power (each verified by reintroducing the bug):
--   * Test 2 fails if any Fortran filetype is added back to ctags_lsp.
--   * Test 3 fails if fortls grows an init_options table, or loses
--     --enable_code_actions from its cmd.
--   * Test 4 fails if a server is enabled unconditionally again.
--   * Test 6 fails if basedpyright's on_init keeps hover/completion/definition,
--     or drops code actions.
--   * Test 7 fails on any difference between a Python server's settings here
--     and in Helix's languages.toml (ty's as settings instead of
--     init_options), or if basedpyright's parse errors pass (they repeat ty's
--     invalid-syntax) or its rule diagnostics are dropped.
--   * Test 8 fails if the fortls handler passes everything (the compiler's
--     errors arrive twice) or drops the masking warning, or if the filter
--     forgets to hand the kept list on to the default handler.
--   * Test 9 fails on any difference from Helix's fortitude settings, such as
--     ignoring S233 (keyword case) here only.
--   * Test 10 fails if vim.g.fortran_naming drifts from Helix's naming table,
--     or if andrew.fortran.setup() overwrites a value the user set first.
--   * Test 11 fails if one gnu or intel flag, the compiler list, the python or
--     the script path differs from [language-server.fortran-compiler], or if
--     the server is enabled with Helix's python missing.
--   * Test 12 fails if the handler stops forwarding to the default one (no
--     compiler diagnostic is ever shown) or stops firing
--     FortranCompilerChecked (<leader>Lw never fills the quickfix list).
--   * Test 13 fails if nvim-lint gets a linter for a filetype a language
--     server lints (the old eslint / cppcheck / gfortran entries: every
--     finding reported twice).
--   * Test 14 fails if luacheck's binary or one flag differs from Helix's, if
--     it stops running from the file's directory (a different .luacheckrc),
--     if a buffer whose directory does not exist (diffview://...) does not
--     run from the working directory instead (the job fails with E472),
--     if E011 is kept / codes lose their letter, or if a column after
--     multibyte or astral text is not converted from luacheck's code points
--     (Helix's `--columns chars`) to bytes.
--   * Test 15 fails if the bashls / clangd / ts_ls / eslint command or
--     settings differ from Helix's (e.g. clangd without --clang-tidy, eslint
--     without the proxy, a missing ignoredCode), if ESLint formats, or if
--     lua_ls's runtime/globals/workspace or binary differ (Helix's runs behind
--     servers/luals-diagnostics-done.py; the binary after its `--` is ours).
--   * Test 16 fails if eslint goes back to lspconfig's root_dir, which leaves
--     a file with no ESLint config unlinted (the proxy's whole point).
--   * Test 17 fails if rust-analyzer is mason's (PATH) copy, its duplicate
--     filter pairs differ from Helix's, or any Helix
--     key differs: allFeatures = true instead of features = [], clippy without
--     pedantic (check.command instead of the overrideCommand script).
--   * Test 18 fails if a formatter's binary or arguments differ from Helix's
--     (e.g. fprettify's old `--indent=2 --whitespace=2`, or mason's prettier).
--   * Test 19 fails if a language is formatted on save while Helix does not
--     (Fortran) or not formatted while Helix does (Python, shell, C, ...).
--   * Test 20 fails if fortitude attaches to, or fprettify formats, a
--     fixed-form file.
--
-- Run with: nvim --headless -u NONE -l tests/lsp_server_config_spec.lua

---@type SpecHelper
local _H =
  dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_eq, assert_true, assert_nil, assert_deep_eq =
  _H.test, _H.assert_eq, _H.assert_true, _H.assert_nil, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path
-- nvim-lint's lua/ for lint.parser (luacheck's parser); `lint` itself is stubbed.
package.path = vim.fn.stdpath("data") .. "/lazy/nvim-lint/lua/?.lua;" .. package.path

---@module "andrew.plugins.lsp.lspconfig"
local plug = dofile(vim.fn.stdpath("config") .. "/lua/andrew/plugins/lsp/lspconfig.lua")

--- Run the real config() with vim.lsp.config/enable captured.
--- `missing` is an optional binary basename that executable() should deny, so
--- the "do not enable a server whose binary is absent" guard can be exercised
--- on a machine where the binary is in fact present.
---@param missing? string
---@return boolean ok, any err, table<string, vim.lsp.Config> captured, (string|string[])[] enabled
local function run_config(missing)
  local captured, enabled = {}, {} ---@type table<string, vim.lsp.Config>, (string|string[])[]
  local real_config, real_enable = vim.lsp.config, vim.lsp.enable
  local real_executable = vim.fn.executable

  vim.lsp.config = setmetatable({}, {
    ---@param _ table
    ---@param name string
    ---@param cfg vim.lsp.Config
    __call = function(_, name, cfg)
      captured[name] = cfg
    end,
  })
  ---@param name string|string[]
  local function fake_enable(name)
    enabled[#enabled + 1] = name
  end
  vim.lsp.enable = fake_enable
  if missing then
    ---@param path string
    ---@return 0|1
    local function fake_executable(path)
      if type(path) == "string" and path:find(missing, 1, true) then
        return 0
      end
      return real_executable(path)
    end
    vim.fn.executable = fake_executable
  end

  local ok, err = pcall(plug.config)

  vim.lsp.config, vim.lsp.enable = real_config, real_enable
  vim.fn.executable = real_executable

  return ok, err, captured, enabled
end

local cfg_ok, cfg_err, captured, enabled = run_config()

---@param name string
---@return boolean
local function is_enabled(name)
  return vim.tbl_contains(enabled, name)
end

test("config() runs and declares the expected servers", function()
  assert_true(cfg_ok, "config() must not error: " .. tostring(cfg_err))
  for _, name in ipairs({
    "lua_ls",
    "fortls",
    "fortitude",
    "fortran_compiler",
    "basedpyright",
    "ty",
    "ruff",
    "ctags_lsp",
    "bashls",
    "clangd",
    "ts_ls",
    "eslint",
  }) do
    assert_true(captured[name] ~= nil, "missing vim.lsp.config for " .. name)
  end
end)

test("ctags_lsp serves C/C++ ONLY -- never Fortran", function()
  local ft = captured.ctags_lsp and captured.ctags_lsp.filetypes
  assert_true(type(ft) == "table", "ctags_lsp must declare filetypes")
  ---@cast ft string[]
  assert_deep_eq(ft, { "c", "cpp" }, "ctags_lsp filetypes must be exactly c/cpp")

  for _, bad in ipairs({ "fortran", "fortran_free", "fortran_fixed", "f90", "f95" }) do
    assert_true(
      not vim.tbl_contains(ft, bad),
      "'" .. bad .. "' must not be here: ctags_lsp duplicates fortls's document symbols"
    )
  end
end)

test("fortls is configured by CLI flags, not initializationOptions", function()
  local f = captured.fortls
  assert_nil(
    f.init_options,
    "fortls ignores initializationOptions entirely -- options must be CLI flags"
  )

  assert_true(type(f.cmd) == "table", "fortls must declare a cmd")
  local flags = {} ---@type table<string, boolean>
  -- Cast: the assertion above checked that cmd is the string[] form, not a function.
  for _, a in
    ipairs(f.cmd --[[@as string[] ]])
  do
    flags[a] = true
  end
  for _, want in ipairs({ "--enable_code_actions", "--hover_signature", "--use_signature_help" }) do
    assert_true(flags[want], "fortls cmd must carry " .. want)
  end
end)

test("a server whose binary is MISSING is not enabled", function()
  -- Both binaries are present on this machine, so the guard is only observable
  -- by denying one. Without this stub the assertion passes even if the guard is
  -- deleted outright -- which is exactly how the first draft of this test let a
  -- mutation through.
  local ok, err, cap, en = run_config("lua-language-server")
  assert_true(ok, "config() must survive a missing binary: " .. tostring(err))

  assert_nil(cap.lua_ls.cmd, "with the binary gone, lua_ls must declare no cmd")
  assert_true(
    not vim.tbl_contains(en, "lua_ls"),
    "lua_ls must NOT be enabled when its binary is missing -- enabling it dies silently"
  )
  -- The other servers are unaffected.
  assert_true(vim.tbl_contains(en, "fortls"), "fortls must still be enabled")
  assert_true(vim.tbl_contains(en, "basedpyright"), "basedpyright must still be enabled")
end)

test("resolved servers ARE enabled, and rust_analyzer never is", function()
  for _, name in ipairs({ "lua_ls", "ctags_lsp", "basedpyright" }) do
    assert_true(captured[name].cmd ~= nil, name .. " binary should resolve on this machine")
    assert_true(is_enabled(name), name .. " must be enabled once its binary resolves")
  end

  -- rust_analyzer belongs to rustaceanvim and must never be enabled here.
  assert_true(not is_enabled("rust_analyzer"), "rust_analyzer is owned by rustaceanvim")
end)

test("basedpyright keeps only diagnostics and code actions", function()
  local on_init = captured.basedpyright.on_init
  assert_true(type(on_init) == "function", "basedpyright must declare on_init")
  ---@cast on_init fun(client: table)
  local client = {
    server_capabilities = {
      positionEncoding = "utf-16",
      textDocumentSync = { openClose = true, change = 2 },
      codeActionProvider = { codeActionKinds = { "quickfix" } },
      executeCommandProvider = { commands = { "basedpyright.addIgnore" } },
      hoverProvider = true,
      completionProvider = { triggerCharacters = { "." } },
      definitionProvider = true,
      referencesProvider = true,
      renameProvider = true,
      signatureHelpProvider = { triggerCharacters = { "(" } },
      inlayHintProvider = true,
      semanticTokensProvider = { full = true },
    },
  }
  on_init(client)
  local caps = client.server_capabilities
  for _, gone in ipairs({
    "hoverProvider",
    "completionProvider",
    "definitionProvider",
    "referencesProvider",
    "renameProvider",
    "signatureHelpProvider",
    "inlayHintProvider",
    "semanticTokensProvider",
  }) do
    assert_nil(caps[gone], gone .. " is ty's job; basedpyright must not advertise it")
  end
  assert_true(caps.codeActionProvider ~= nil, "basedpyright's ignore-comment quick fixes must stay")
  assert_true(
    caps.textDocumentSync ~= nil,
    "without textDocumentSync basedpyright never sees the buffer"
  )
end)

--- Helix's languages.toml, decoded once. It names no home directory; Helix's
--- resolve-languages.py prints it with this machine's absolute commands and
--- paths for the forms Helix needs, which is what nvim's config holds.
---@type table?
local helix_toml
---@return table
local function helix()
  if not helix_toml then
    local toml = vim.fn.expand("~/.config/helix/languages.toml")
    assert_true(vim.fn.filereadable(toml) == 1, "Helix config not found at " .. toml)
    local resolver = vim.fn.expand("~/.config/helix/resolve-languages.py")
    local res = vim.system({ "python3", resolver, toml }, { text = true }):wait()
    assert_true(res.code == 0, "could not read " .. toml .. ": " .. tostring(res.stderr))
    helix_toml = vim.json.decode(res.stdout)
  end
  return helix_toml
end

--- Helix's [language-server] tables.
---@return table<string, table>
local function helix_servers()
  return helix()["language-server"]
end

--- Helix's [[language]] table named `name`.
---@param name string
---@return table
local function helix_language(name)
  for _, lang in ipairs(helix().language) do
    if lang.name == name then
      return lang
    end
  end
  error("languages.toml has no [[language]] named " .. name)
end

test("Python servers carry the same settings as Helix", function()
  local helix = helix_servers()
  -- Helix sends ty's config as initializationOptions, where ty reads it.
  assert_deep_eq(captured.ty.init_options, helix.ty.config, "ty settings differ from Helix's")
  assert_nil(
    captured.ty.settings,
    "ty's settings go out once, as initializationOptions, as in Helix"
  )
  assert_deep_eq(captured.ruff.init_options, helix.ruff.config, "ruff settings differ from Helix's")
  assert_deep_eq(
    captured.basedpyright.settings,
    helix.basedpyright.config,
    "basedpyright settings differ from Helix's"
  )

  -- basedpyright's parse errors (no code) repeat ty's invalid-syntax; Helix
  -- drops them with lsp-diagnostic-filter.py --keep-code '^report'.
  local args = helix.basedpyright.args
  local at = vim.fn.index(args, "--keep-code")
  assert_true(
    at >= 0 and args[at + 2] == "^report",
    "Helix must run basedpyright behind --keep-code '^report'"
  )
  local handler = captured.basedpyright.handlers
    and captured.basedpyright.handlers["textDocument/publishDiagnostics"]
  assert_true(type(handler) == "function", "basedpyright must declare a publishDiagnostics handler")
  ---@cast handler fun(err: any, result: table, ctx: table)
  local passed ---@type table?
  local default = vim.lsp.handlers["textDocument/publishDiagnostics"]
  vim.lsp.handlers["textDocument/publishDiagnostics"] = function(_, result)
    passed = result
  end
  local ok, err = pcall(handler, nil, {
    uri = "file:///tmp/x.py",
    diagnostics = {
      {
        code = "reportMatchNotExhaustive",
        message = "Cases within match statement do not exhaustively handle all values",
        range = {},
      },
      { message = '"(" was not closed', range = {} },
      { message = "Expected expression", range = {} },
    },
  }, { method = "textDocument/publishDiagnostics", client_id = 1 })
  vim.lsp.handlers["textDocument/publishDiagnostics"] = default
  assert_true(ok, "handler must not error: " .. tostring(err))
  assert_true(passed ~= nil, "the kept diagnostics must reach the default handler")
  ---@cast passed -nil
  assert_deep_eq(
    vim.tbl_map(function(d)
      return d.code
    end, passed.diagnostics),
    { "reportMatchNotExhaustive" },
    "only basedpyright's rule diagnostics may pass"
  )
end)

test(
  "fortls publishes only the masking warning; the rest is the compiler's and fortitude's",
  function()
    local handler = captured.fortls.handlers
      and captured.fortls.handlers["textDocument/publishDiagnostics"]
    assert_true(type(handler) == "function", "fortls must declare a publishDiagnostics handler")
    ---@cast handler fun(err: any, result: table, ctx: table)

    local passed ---@type table?
    local default = vim.lsp.handlers["textDocument/publishDiagnostics"]
    vim.lsp.handlers["textDocument/publishDiagnostics"] = function(_, result)
      passed = result
    end
    local ok, err = pcall(handler, nil, {
      uri = "file:///tmp/x.f90",
      diagnostics = {
        { message = 'Variable "tally" masks variable in parent scope', range = {} },
        { message = 'Line length exceeds "max_line_length" (132)', range = {} },
        { message = 'Variable "n" declared twice in scope', range = {} },
      },
    }, { method = "textDocument/publishDiagnostics", client_id = 1 })
    vim.lsp.handlers["textDocument/publishDiagnostics"] = default

    assert_true(ok, "handler must not error: " .. tostring(err))
    assert_true(passed ~= nil, "the kept diagnostics must reach the default handler")
    ---@cast passed -nil
    assert_deep_eq(
      vim.tbl_map(function(d)
        return d.message
      end, passed.diagnostics),
      { 'Variable "tally" masks variable in parent scope' },
      "only the masking warning may pass"
    )
  end
)

test("fortitude carries Helix's settings", function()
  local ours = captured.fortitude.init_options
  assert_true(
    ours ~= nil,
    "fortitude reads initializationOptions.settings: init_options must be set"
  )
  assert_deep_eq(ours, helix_servers().fortitude.config, "fortitude settings differ from Helix's")
  assert_true(is_enabled("fortitude"), "fortitude must be enabled once its binary resolves")
end)

test("the naming convention is Helix's, and a value set first is kept", function()
  assert_deep_eq(
    vim.g.fortran_naming,
    helix_servers()["fortran-extras"].config.naming,
    "vim.g.fortran_naming differs from Helix's [language-server.fortran-extras.config.naming]"
  )

  vim.g.fortran_naming = false
  run_config()
  assert_true(vim.g.fortran_naming == false, "setup() must not overwrite a value the user set")
  vim.g.fortran_naming = nil
end)

test("fortran_compiler is Helix's server, started with Helix's command and settings", function()
  local theirs = helix_servers()["fortran-compiler"]
  local ours = captured.fortran_compiler
  assert_deep_eq(
    ours.cmd,
    vim.list_extend({ theirs.command }, theirs.args),
    "fortran_compiler cmd differs from Helix's command + args"
  )
  assert_deep_eq(
    ours.init_options,
    theirs.config,
    "fortran_compiler settings (compilers, gnu/intel flags) differ from Helix's"
  )
  assert_true(
    is_enabled("fortran_compiler"),
    "fortran_compiler must be enabled while its python and script exist"
  )

  local _, _, _, en = run_config("miniconda3/bin/python3")
  assert_true(
    not vim.tbl_contains(en, "fortran_compiler"),
    "fortran_compiler must NOT be enabled when Helix's python is missing"
  )
end)

test("fortran_compiler's diagnostics reach the buffer and announce the checked file", function()
  local handler = captured.fortran_compiler.handlers
    and captured.fortran_compiler.handlers["textDocument/publishDiagnostics"]
  assert_true(
    type(handler) == "function",
    "fortran_compiler must declare a publishDiagnostics handler"
  )
  ---@cast handler fun(err: any, result: table, ctx: table)

  local passed, announced ---@type table?, string?
  local default = vim.lsp.handlers["textDocument/publishDiagnostics"]
  vim.lsp.handlers["textDocument/publishDiagnostics"] = function(_, result)
    passed = result
  end
  local au = vim.api.nvim_create_autocmd("User", {
    pattern = "FortranCompilerChecked",
    callback = function(ev)
      announced = ev.data.uri
    end,
  })
  local result =
    { uri = "file:///tmp/x.f90", diagnostics = { { message = "Unused variable 'n'", range = {} } } }
  local ok, err =
    pcall(handler, nil, result, { method = "textDocument/publishDiagnostics", client_id = 1 })
  vim.lsp.handlers["textDocument/publishDiagnostics"] = default
  vim.api.nvim_del_autocmd(au)

  assert_true(ok, "handler must not error: " .. tostring(err))
  assert_true(passed == result, "every compiler diagnostic must reach the default handler")
  assert_eq(
    announced,
    "file:///tmp/x.f90",
    "FortranCompilerChecked must carry the checked file's uri"
  )
end)

--- nvim-lint's state after the real linting.lua config() ran against a stub.
---@return { linters: table<string, any>, linters_by_ft: table<string, string[]> }
local function lint_config()
  local fake_lint = { linters = {}, linters_by_ft = {}, try_lint = function() end }
  package.loaded["lint"] = fake_lint
  local spec = dofile(vim.fn.stdpath("config") .. "/lua/andrew/plugins/linting.lua")
  local ok, err = pcall(spec.config)
  package.loaded["lint"] = nil
  assert_true(ok, "linting.lua config() must not error: " .. tostring(err))
  return fake_lint
end

test("nvim-lint lints only what no language server lints (no second copy)", function()
  local by_ft = lint_config().linters_by_ft
  for _, ft in ipairs({
    "fortran",
    "fortran_free",
    "fortran_fixed", -- fortran_compiler, fortitude
    "javascript",
    "typescript",
    "javascriptreact",
    "typescriptreact",
    "vue", -- eslint
    "c",
    "cpp", -- clangd's clang-tidy
    "sh",
    "bash", -- bash-language-server's ShellCheck
    "python", -- ruff
  }) do
    local linters = by_ft[ft]
    assert_true(
      linters == nil or #linters == 0,
      "nvim-lint must not lint " .. ft .. ": a language server already reports it"
    )
  end
end)

test("luacheck runs Helix's binary and flags, and drops E011 as Helix does", function()
  local server = helix_servers().luacheck
  local sep = assert(vim.iter(ipairs(server.args)):find(function(_, a)
    return a == "--"
  end))
  local theirs = vim.list_slice(server.args, sep + 1)
  local skip = server.args[assert(vim.iter(ipairs(server.args)):find(function(_, a)
    return a == "--skip-code"
  end)) + 1]

  local lint = lint_config()
  assert_deep_eq(lint.linters_by_ft.lua, { "luacheck" }, "Lua must be linted by luacheck")
  local virtual_buf = vim.api.nvim_create_buf(true, false)
  vim.api.nvim_buf_set_name(virtual_buf, "diffview:///tmp/nvim-parity/.git/:0:/x.lua")
  vim.api.nvim_set_current_buf(virtual_buf)
  assert_eq(
    lint.linters.luacheck().cwd,
    vim.fn.getcwd(),
    "luacheck must run from the working directory when the buffer's directory does not exist"
  )
  vim.api.nvim_buf_delete(virtual_buf, { force = true })
  -- The file's directory must exist for luacheck to run from it.
  vim.fn.mkdir("/tmp/nvim-parity", "p")
  local buf = vim.api.nvim_create_buf(true, false)
  vim.api.nvim_buf_set_name(buf, "/tmp/nvim-parity/x.lua")
  vim.api.nvim_set_current_buf(buf)
  local ours = lint.linters.luacheck()
  vim.fn.delete("/tmp/nvim-parity", "rf")
  assert_eq(ours.cmd, theirs[1], "luacheck binary differs from Helix's")
  assert_deep_eq(
    ours.args,
    vim.tbl_map(function(a)
      return (a:gsub("{file}", "/tmp/nvim-parity/x.lua"))
    end, vim.list_slice(theirs, 2)),
    "luacheck flags differ from Helix's"
  )
  assert_eq(
    ours.cwd,
    "/tmp/nvim-parity",
    "luacheck must run from the file's directory (.luacheckrc lookup)"
  )
  local columns = server.args[assert(vim.iter(ipairs(server.args)):find(function(_, a)
    return a == "--columns"
  end)) + 1]
  assert_eq(
    columns,
    "chars",
    "Helix reads luacheck's columns as code points (update this spec with it)"
  )

  vim.api.nvim_buf_set_lines(buf, 0, -1, false, {
    "local s = '日本語é'; local y = 1; y = 2",
    "local t = '𝄞𝄞'; local z = 1; z = 2",
  })
  local diags = ours.parser(
    table.concat({
      "/tmp/nvim-parity/x.lua:1:7-7: (E011) expected expression near 'end'",
      "/tmp/nvim-parity/x.lua:1:25-25: (W311) value assigned to variable 'y' is overwritten on line 1 before use",
      "/tmp/nvim-parity/x.lua:2:23-23: (W311) value assigned to variable 'z' is overwritten on line 2 before use",
    }, "\n"),
    buf,
    "/tmp/nvim-parity"
  )
  vim.api.nvim_buf_delete(buf, { force = true })
  assert_eq(skip, "^E011$", "Helix's luacheck skips E011 (update this spec with it)")
  assert_deep_eq(
    vim.tbl_map(function(d)
      return d.code
    end, diags),
    { "W311", "W311" },
    "E011 must be dropped and codes keep their letter, as Helix's"
  )
  -- `y` is code point 24 but byte 31; `z` is code point 22 but byte 28.
  assert_deep_eq(
    vim.tbl_map(function(d)
      return { d.col, d.end_col }
    end, diags),
    { { 31, 32 }, { 28, 29 } },
    "luacheck's code-point columns must become byte columns"
  )
end)

test(
  "bash, C/C++, TypeScript, ESLint and Lua servers carry Helix's command and settings",
  function()
    local helix_srv = helix_servers()
    ---@param name string
    ---@return string[]
    local function helix_cmd(name)
      return vim.list_extend({ helix_srv[name].command }, helix_srv[name].args or {})
    end
    for ours, theirs in pairs({
      bashls = "bash-language-server",
      clangd = "clangd",
      ts_ls = "typescript-language-server",
      eslint = "vscode-eslint-language-server",
    }) do
      assert_deep_eq(
        captured[ours].cmd,
        helix_cmd(theirs),
        ours .. " cmd differs from Helix's " .. theirs
      )
      assert_true(is_enabled(ours), ours .. " must be enabled while its command exists")
    end
    assert_deep_eq(
      captured.bashls.settings,
      helix_srv["bash-language-server"].config,
      "bashls settings differ"
    )
    assert_deep_eq(
      captured.ts_ls.settings,
      helix_srv["typescript-language-server"].config,
      "ts_ls settings differ"
    )

    -- ESLint: every Helix setting, plus `format = false` (Helix leaves it unset,
    -- which the server reads as false; lspconfig's stock config sets true).
    for key, value in pairs(helix_srv["vscode-eslint-language-server"].config) do
      assert_deep_eq(
        captured.eslint.settings[key],
        value,
        "eslint setting " .. key .. " differs from Helix's"
      )
    end
    assert_true(captured.eslint.settings.format == false, "ESLint must not format: Prettier does")

    -- Helix's command is servers/luals-diagnostics-done.py -- BINARY --preview:
    -- a report for every analysed version, which omp waits for; nvim does not.
    local luals_args = helix_srv["lua-language-server"].args
    local luals_sep = assert(vim.iter(ipairs(luals_args)):find(function(_, a)
      return a == "--"
    end))
    assert_eq(
      captured.lua_ls.cmd[1],
      luals_args[luals_sep + 1],
      "lua_ls binary differs from Helix's"
    )
    -- Helix names the runtime through the ~/.local/opt/nvim link, nvim by
    -- $VIMRUNTIME, its real path: compare where each library path leads. A
    -- path that does not exist stays as written, and differs.
    ---@param lua table<string, any>
    ---@return table<string, any>
    local function resolved(lua)
      local workspace = vim.deepcopy(lua.workspace)
      workspace.library = vim.tbl_map(function(path)
        return vim.uv.fs_realpath(path) or path
      end, workspace.library)
      return vim.tbl_extend("force", lua, { workspace = workspace })
    end
    local ours_lua = resolved(captured.lua_ls.settings.Lua)
    for key, value in pairs(resolved(helix_srv["lua-language-server"].config.Lua)) do
      assert_deep_eq(ours_lua[key], value, "lua_ls Lua." .. key .. " differs from Helix's")
    end
  end
)

test("ESLint attaches to a file with no ESLint config of its own", function()
  local dir = vim.fn.tempname()
  vim.fn.mkdir(dir, "p")
  local buf = vim.api.nvim_create_buf(true, false)
  vim.api.nvim_buf_set_name(buf, dir .. "/x.ts")
  local root ---@type string?
  captured.eslint.root_dir(buf, function(r)
    root = r
  end)
  vim.api.nvim_buf_delete(buf, { force = true })
  vim.fn.delete(dir, "rf")
  assert_true(
    root ~= nil,
    "eslint must attach: the proxy lints such a file with ~/.config/eslint/eslint.config.mjs"
  )
end)

test("rust-analyzer carries Helix's command and settings", function()
  local theirs = helix_servers()["rust-analyzer"]
  local saved = vim.g.rustaceanvim
  dofile(vim.fn.stdpath("config") .. "/lua/andrew/plugins/rustaceanvim.lua").init()
  local server = vim.g.rustaceanvim.server
  vim.g.rustaceanvim = saved
  assert_deep_eq(
    server.cmd,
    vim.list_extend({ theirs.command }, theirs.args),
    "rust-analyzer command, filter pairs or binary differ from Helix's"
  )
  local ours = server.default_settings["rust-analyzer"]
  for key, value in pairs(theirs.config) do
    assert_deep_eq(ours[key], value, "rust-analyzer." .. key .. " differs from Helix's")
  end
end)

--- conform.setup()'s options, from the real plugin spec with conform stubbed.
---@return conform.setupOpts
local function conform_opts()
  local opts ---@type conform.setupOpts?
  package.loaded["conform"] = {
    setup = function(o)
      opts = o
    end,
  }
  local spec = dofile(vim.fn.stdpath("config") .. "/lua/andrew/plugins/formatting/conform.lua")
  spec.config()
  package.loaded["conform"] = nil
  assert_true(opts ~= nil, "conform.lua must call conform.setup")
  ---@cast opts -nil
  return opts
end

--- Is conform's formatter `ours` the command and arguments of Helix's `theirs`?
--- Helix names the buffer's absolute path %{file_path_absolute}, conform
--- $FILENAME; a bare Helix command is matched by name.
---@param ours conform.FormatterConfigOverride
---@param theirs { command: string, args: string[] }
---@param label string
local function assert_same_formatter(ours, theirs, label)
  local args = vim.tbl_map(function(a)
    return a == "%{file_path_absolute}" and "$FILENAME" or a
  end, theirs.args)
  assert_deep_eq(ours.args, args, label .. ": formatter args differ from Helix's")
  local command = theirs.command:find("/", 1, true) and ours.command
    or vim.fs.basename(ours.command)
  assert_eq(command, theirs.command, label .. ": formatter binary differs from Helix's")
end

-- nvim filetype -> Helix language name.
local HELIX_LANGUAGE = {
  fortran = "fortran",
  python = "python",
  lua = "lua",
  rust = "rust",
  c = "c",
  cpp = "cpp",
  sh = "bash",
  typescript = "typescript",
  typescriptreact = "tsx",
  javascript = "javascript",
  javascriptreact = "jsx",
}

test("every formatter runs with Helix's command and arguments", function()
  local opts = conform_opts()
  for ft, lang in pairs(HELIX_LANGUAGE) do
    local theirs = helix_language(lang).formatter
    if theirs then
      local name =
        assert(opts.formatters_by_ft[ft], ft .. " has a Helix formatter but none here")[1]
      assert_same_formatter(opts.formatters[name], theirs, ft)
    end
  end
end)

test("a file is formatted on save exactly when Helix formats it on save", function()
  local format_on_save = conform_opts().format_on_save
  assert_true(type(format_on_save) == "function", "format_on_save must be the gated function")
  ---@cast format_on_save fun(bufnr: integer): table?
  local buf = vim.api.nvim_create_buf(false, true)
  for ft, lang in pairs(HELIX_LANGUAGE) do
    vim.bo[buf].filetype = ft
    assert_eq(
      format_on_save(buf) ~= nil,
      helix_language(lang)["auto-format"] == true,
      ft .. ": format-on-save differs from Helix's auto-format for " .. lang
    )
  end
  vim.api.nvim_buf_delete(buf, { force = true })
end)

test(
  "fixed-form Fortran gets fortitude and fprettify exactly when Helix's fortran-fixed does",
  function()
    local fixed = helix_language("fortran-fixed")
    local fprettify = conform_opts().formatters.fprettify
    for name, is_fixed in pairs({
      ["/tmp/nvim-parity/x.f"] = true,
      ["/tmp/nvim-parity/x.f90"] = false,
    }) do
      local buf = vim.api.nvim_create_buf(true, false)
      vim.api.nvim_buf_set_name(buf, name)
      vim.bo[buf].filetype = "fortran"
      local attached = false
      captured.fortitude.root_dir(buf, function()
        attached = true
      end)
      local formats = fprettify.condition(fprettify, { buf = buf })
      vim.api.nvim_buf_delete(buf, { force = true })
      assert_eq(
        attached,
        not is_fixed or vim.tbl_contains(fixed["language-servers"], "fortitude"),
        name .. ": fortitude attaches differently from Helix"
      )
      assert_eq(
        formats,
        not is_fixed or fixed.formatter ~= nil,
        name .. ": fprettify runs differently from Helix"
      )
    end
  end
)

-- mason-lspconfig used to enable every server mason had installed. It was
-- removed (it parsed the mason registry on every file open), so lspconfig.lua
-- now does it. Losing one of these is silent: the buffer simply opens with one
-- client fewer.
test("mason-installed servers are enabled, and only while mason has them", function()
  for _, name in ipairs({ "emmet_ls", "prismals" }) do
    assert_true(is_enabled(name), name .. " is in mason's ensure_installed and must be enabled")
  end

  local _, _, _, en = run_config("emmet-ls")
  assert_true(
    not vim.tbl_contains(en, "emmet_ls"),
    "emmet_ls must NOT be enabled without its mason binary"
  )
  assert_true(vim.tbl_contains(en, "prismals"), "the other mason servers must be unaffected")
end)

-- Capabilities go out once, in `initialize`. They used to come from
-- require("blink.cmp"), which is no longer loaded when a file opens; if the
-- static replacement is dropped, servers stop sending snippet completions and
-- nothing reports it.
test("every server is told the client supports snippet completion", function()
  local defaults = captured["*"]
  assert_true(defaults ~= nil, "vim.lsp.config('*') must be declared")
  local item = assert(defaults.capabilities.textDocument.completion.completionItem)
  assert_true(item.snippetSupport, "snippetSupport must be advertised")
  assert_true(item.insertReplaceSupport, "insertReplaceSupport must be advertised")
end)

_H.finish({ style = "results", exit = "os" })
