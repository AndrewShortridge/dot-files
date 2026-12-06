-- Spec for the server declarations in lua/andrew/plugins/lsp/lspconfig.lua.
--
-- Pins five fixes that are each invisible when they regress:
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
--     and in Helix's languages.toml.
--   * Test 8 fails if the fortls handler passes everything (the compiler's
--     errors arrive twice) or drops the masking warning, or if the filter
--     forgets to hand the kept list on to the default handler.
--   * Test 9 fails on any difference from Helix's fortitude settings, such as
--     ignoring S233 (keyword case) here only.
--   * Test 10 fails if vim.g.fortran_naming drifts from Helix's naming table,
--     or if andrew.fortran.setup() overwrites a value the user set first.
--
-- Run with: nvim --headless -u NONE -l tests/lsp_server_config_spec.lua

---@type SpecHelper
local _H = dofile((debug.getinfo(1, "S").source:gsub("^@", "")):match("^(.*)[/\\]") .. "/spec_helper.lua")
local test, assert_true, assert_nil, assert_deep_eq =
  _H.test, _H.assert_true, _H.assert_nil, _H.assert_deep_eq

package.path = vim.fn.stdpath("config") .. "/lua/?.lua;" .. package.path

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
  for _, name in ipairs({ "lua_ls", "fortls", "fortitude", "basedpyright", "ty", "ruff", "ctags_lsp" }) do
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
  assert_nil(f.init_options, "fortls ignores initializationOptions entirely -- options must be CLI flags")

  assert_true(type(f.cmd) == "table", "fortls must declare a cmd")
  local flags = {} ---@type table<string, boolean>
  -- Cast: the assertion above checked that cmd is the string[] form, not a function.
  for _, a in ipairs(f.cmd --[[@as string[] ]]) do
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
    "hoverProvider", "completionProvider", "definitionProvider", "referencesProvider",
    "renameProvider", "signatureHelpProvider", "inlayHintProvider", "semanticTokensProvider",
  }) do
    assert_nil(caps[gone], gone .. " is ty's job; basedpyright must not advertise it")
  end
  assert_true(caps.codeActionProvider ~= nil, "basedpyright's ignore-comment quick fixes must stay")
  assert_true(caps.textDocumentSync ~= nil, "without textDocumentSync basedpyright never sees the buffer")
end)

--- Helix's [language-server] tables, decoded from languages.toml.
---@return table<string, table>
local function helix_servers()
  local toml = vim.fn.expand("~/.config/helix/languages.toml")
  assert_true(vim.fn.filereadable(toml) == 1, "Helix config not found at " .. toml)
  local res = vim.system({
    "python3", "-c",
    "import json, sys, tomllib; print(json.dumps(tomllib.load(open(sys.argv[1], 'rb'))['language-server']))",
    toml,
  }, { text = true }):wait()
  assert_true(res.code == 0, "could not read " .. toml .. ": " .. tostring(res.stderr))
  return vim.json.decode(res.stdout)
end

test("Python servers carry the same settings as Helix", function()
  local helix = helix_servers()
  assert_deep_eq(captured.ty.settings, helix.ty.config, "ty settings differ from Helix's")
  assert_deep_eq(captured.ruff.init_options, helix.ruff.config, "ruff settings differ from Helix's")
  assert_deep_eq(captured.basedpyright.settings, helix.basedpyright.config, "basedpyright settings differ from Helix's")
end)

test("fortls publishes only the masking warning; the rest is the compiler's and fortitude's", function()
  local handler = captured.fortls.handlers and captured.fortls.handlers["textDocument/publishDiagnostics"]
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
      { message = "Line length exceeds \"max_line_length\" (132)", range = {} },
      { message = 'Variable "n" declared twice in scope', range = {} },
    },
  }, { method = "textDocument/publishDiagnostics", client_id = 1 })
  vim.lsp.handlers["textDocument/publishDiagnostics"] = default

  assert_true(ok, "handler must not error: " .. tostring(err))
  assert_true(passed ~= nil, "the kept diagnostics must reach the default handler")
  ---@cast passed -nil
  assert_deep_eq(
    vim.tbl_map(function(d) return d.message end, passed.diagnostics),
    { 'Variable "tally" masks variable in parent scope' },
    "only the masking warning may pass"
  )
end)

test("fortitude carries Helix's settings", function()
  local ours = captured.fortitude.init_options
  assert_true(ours ~= nil, "fortitude reads initializationOptions.settings: init_options must be set")
  assert_deep_eq(ours, helix_servers().fortitude.config, "fortitude settings differ from Helix's")
  assert_true(is_enabled("fortitude"), "fortitude must be enabled once its binary resolves")
end)

test("the naming convention is Helix's, and a value set first is kept", function()
  assert_deep_eq(vim.g.fortran_naming, helix_servers()["fortran-extras"].config.naming,
    "vim.g.fortran_naming differs from Helix's [language-server.fortran-extras.config.naming]")

  vim.g.fortran_naming = false
  run_config()
  assert_true(vim.g.fortran_naming == false, "setup() must not overwrite a value the user set")
  vim.g.fortran_naming = nil
end)

-- mason-lspconfig used to enable every server mason had installed. It was
-- removed (it parsed the mason registry on every file open), so lspconfig.lua
-- now does it. Losing one of these is silent: the buffer simply opens with one
-- client fewer.
test("mason-installed servers are enabled, and only while mason has them", function()
  for _, name in ipairs({ "emmet_ls", "eslint", "prismals" }) do
    assert_true(is_enabled(name), name .. " is in mason's ensure_installed and must be enabled")
  end

  local _, _, _, en = run_config("emmet-ls")
  assert_true(not vim.tbl_contains(en, "emmet_ls"), "emmet_ls must NOT be enabled without its mason binary")
  assert_true(vim.tbl_contains(en, "eslint"), "the other mason servers must be unaffected")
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
