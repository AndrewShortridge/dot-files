-- =============================================================================
-- Linter Configuration (nvim-lint)
-- =============================================================================
-- Configures nvim-lint for running external linters on code.
-- Linters run automatically when a buffer gets its filetype (i.e. on open), on
-- write, and on insert leave.
--
-- Fortran has no nvim-lint linter: its compiler diagnostics come from the
-- fortran_compiler language server (lsp/lspconfig.lua), Helix's server with
-- Helix's flags. The Fortran keys of the Lint group live here all the same.

return {
  -- Plugin: nvim-lint - Asynchronous linter plugin for Neovim
  -- Repository: https://github.com/mfussenegger/nvim-lint
  "mfussenegger/nvim-lint",

  -- Filetypes: only load for filetypes that have a configured linter (Lua) or
  -- Lint keys (Fortran: <leader>Ll/Lw/Lc/Lk...). Server-less / linter-less
  -- filetypes (markdown, text, ...) never drag nvim-lint in and avoid a no-op
  -- try_lint autocmd firing on every buffer event.
  ft = {
    "lua",
    "fortran",
    "fortran_free",
    "fortran_fixed",
  },

  -- =============================================================================
  -- Plugin Configuration
  -- =============================================================================
  config = function()
    -- Load lint module
    local lint = require("lint")

    -- =============================================================================
    -- Missing-linter Guard
    -- =============================================================================
    -- nvim-lint spawns its command unconditionally. When the binary is not
    -- installed, uv.spawn fails and nvim-lint raises an ERROR notification from
    -- inside whatever autocmd invoked it -- which aborts the autocmd chain and
    -- surfaces as e.g.
    --   Error in BufReadPost Autocommands for "*": Error running eslint: ENOENT
    -- on EVERY file open of that filetype. A linter is a tool that may or may
    -- not be present on a given machine, so a missing one must be a silent
    -- no-op, not an error.
    --
    -- `filter` is nvim-lint's supported hook: it runs after the linter table is
    -- resolved, so `linter.cmd` is available (and may itself be a function).
    local function linter_available(linter)
      local cmd = linter.cmd
      if type(cmd) == "function" then
        local ok, resolved = pcall(cmd)
        if not ok then
          return false
        end
        cmd = resolved
      end
      return type(cmd) == "string" and cmd ~= "" and vim.fn.executable(cmd) == 1
    end

    -- Lint with missing binaries skipped. Automatic (autocmd) callers stay
    -- silent; manual callers pass notify_missing to learn why nothing ran,
    -- since silence in response to an explicit keypress reads as a broken key.
    local function try_lint_available(names, notify_missing)
      if notify_missing then
        local wanted = names
        if type(wanted) == "string" then
          wanted = { wanted }
        end
        wanted = wanted or lint.linters_by_ft[vim.bo.filetype] or {}
        local missing = {}
        for _, name in ipairs(wanted) do
          ---@type lint.Linter|(fun():lint.Linter)|nil
          local l = lint.linters[name]
          if type(l) == "function" then
            local ok, resolved = pcall(l)
            l = ok and resolved or nil
          end
          if not l or not linter_available(l) then
            table.insert(missing, name)
          end
        end
        if #missing > 0 then
          vim.notify(
            "Lint: not installed, skipped: " .. table.concat(missing, ", "),
            vim.log.levels.WARN
          )
        end
      end
      lint.try_lint(names, { filter = linter_available })
    end

    -- =============================================================================
    -- luacheck
    -- =============================================================================
    -- The ruff of the Lua split (lua-language-server is ty, stylua formats):
    -- ONLY what lua-language-server lacks -- dead stores, loops that run at
    -- most once, cyclomatic complexity over 10, error-prone negations. The
    -- rest is ignored in ~/.config/luacheck/.luacheckrc (a project's
    -- .luacheckrc wins). Helix's binary and flags ([language-server.luacheck]
    -- in ~/.config/helix/languages.toml, where servers/cli-lint-server.py feeds
    -- them the buffer the same way; tests/lsp_server_config_spec.lua fails when
    -- they drift). The buffer goes in on stdin, so it is checked as you type;
    -- `--filename` keeps .luacheckrc `files` sections applying, and cwd = the
    -- file's directory makes luacheck find the same .luacheckrc. A buffer whose
    -- directory does not exist runs from Neovim's working directory instead:
    -- a virtual buffer with a Lua filetype (diffview.nvim's diffview:///...,
    -- fugitive://...) or a new file in a directory not yet created. A cwd that
    -- does not exist fails the job ("lint.lua:339: Vim:E472: Command failed").
    -- E011 (syntax error) is dropped, as Helix's --skip-code does:
    -- lua-language-server reports it. Codes keep their letter (W311), as there.
    -- luacheck counts columns in code points (Helix's `--columns chars`);
    -- vim.diagnostic counts bytes, so they are converted on the linted line.
    local luacheck_parser = require("lint.parser").from_pattern(
      "[^:]+:(%d+):(%d+)-(%d+): %((([EW])%d+)%) (.*)",
      { "lnum", "col", "end_col", "code", "severity", "message" },
      { W = vim.diagnostic.severity.WARN, E = vim.diagnostic.severity.ERROR },
      { source = "luacheck" },
      { end_col_offset = 0 }
    )
    lint.linters.luacheck = function()
      local file = vim.api.nvim_buf_get_name(0)
      local file_directory = file ~= "" and vim.fs.dirname(file) or nil
      return {
        cmd = vim.fn.expand("$HOME/.local/bin/luacheck"),
        stdin = true,
        args = {
          "--formatter",
          "plain",
          "--codes",
          "--ranges",
          "--no-color",
          "--filename",
          file,
          "-",
        },
        ignore_exitcode = true,
        cwd = file_directory and vim.fn.isdirectory(file_directory) == 1 and file_directory
          or vim.fn.getcwd(),
        parser = function(output, bufnr, cwd)
          local kept = {}
          for _, d in ipairs(luacheck_parser(output, bufnr, cwd)) do
            if d.code ~= "E011" then
              local line = vim.api.nvim_buf_get_lines(bufnr, d.lnum, d.lnum + 1, false)[1] or ""
              d.col = vim.str_byteindex(line, "utf-32", d.col, false)
              d.end_col = vim.str_byteindex(line, "utf-32", d.end_col, false)
              kept[#kept + 1] = d
            end
          end
          return kept
        end,
      }
    end

    -- =============================================================================
    -- Linter Mapping by File Type
    -- =============================================================================
    -- Everything else is linted by a language server (lsp/lspconfig.lua), as
    -- in Helix: Python by ruff, Fortran by fortran_compiler and fortitude,
    -- JS/TS by ESLint, C/C++ by clangd's clang-tidy, shell by
    -- bash-language-server's ShellCheck. A second copy here repeated every
    -- finding.
    lint.linters_by_ft = {
      lua = { "luacheck" },
    }

    -- =============================================================================
    -- Auto-lint Autocommands
    -- =============================================================================
    -- Run linters automatically on various events

    -- The ONE auto-lint autocmd, for every filetype, firing once per event:
    --   * A second, Fortran-only autocmd on BufReadPost/BufWritePost used to
    --     sit beside it. This one already matched those buffers, so every
    --     save compiled twice.
    --   * BufReadPost is not listed: FileType follows every read (first open,
    --     :edit!, an autoread reload), so listing both linted each open twice.
    vim.api.nvim_create_autocmd({ "FileType", "BufWritePost", "InsertLeave" }, {
      group = vim.api.nvim_create_augroup("AndrewLinting", { clear = true }),
      callback = function()
        try_lint_available()
      end,
    })

    -- =============================================================================
    -- Manual Lint Keybindings
    -- =============================================================================

    local keymap = vim.keymap

    local FORTRAN_FILETYPES = { fortran = true, fortran_free = true, fortran_fixed = true }

    --- The fortran_compiler client attached to `buf`; nil, after saying so,
    --- when there is none.
    ---@param buf integer
    ---@return vim.lsp.Client?
    local function fortran_compiler(buf)
      local client = vim.lsp.get_clients({ bufnr = buf, name = "fortran_compiler" })[1]
      if not client then
        vim.notify(
          "fortran_compiler is not attached here (:checkhealth vim.lsp)",
          vim.log.levels.WARN
        )
      end
      return client
    end

    --- Have the server compile `buf` again: it compiles on didSave, from the
    --- file on disk, exactly as after a :write.
    ---@param client vim.lsp.Client
    ---@param buf integer
    local function recompile(client, buf)
      client:notify("textDocument/didSave", { textDocument = { uri = vim.uri_from_bufnr(buf) } })
    end

    -- Run the linters for the current buffer. Fortran: the case rule and the
    -- compiler server, whose diagnostics replace its last ones (no second
    -- copy in a namespace of this file's).
    keymap.set("n", "<leader>Ll", function()
      local buf = vim.api.nvim_get_current_buf()
      if not FORTRAN_FILETYPES[vim.bo[buf].filetype] then
        try_lint_available(nil, true)
        return
      end

      -- House lowercase name rule (andrew.fortran.case), in its own namespace.
      require("andrew.fortran.case").check(buf)

      local client = fortran_compiler(buf)
      if client then
        recompile(client, buf)
        if vim.bo[buf].modified then
          vim.notify(
            "Lint: the compiler checks the file as saved; :w to include this edit",
            vim.log.levels.INFO
          )
        end
      end
    end, { desc = "Lint: run linters for current buffer" })

    -- Buffers <leader>Lw loaded that were not open before; <leader>LW closes them.
    local workspace_bufs = {} ---@type table<integer, true>
    local workspace_group =
      vim.api.nvim_create_augroup("AndrewFortranWorkspaceCheck", { clear = true })

    -- Compile every Fortran source of the project with the fortran_compiler
    -- server. Each file is loaded into a buffer, which the Fortran servers
    -- attach to like any other, and the server compiles it on didOpen (an
    -- already open file is compiled again). Its diagnostics are the server's,
    -- one copy per file; the quickfix list collects them once every file has
    -- been reported (lspconfig.lua's handler fires FortranCompilerChecked).
    keymap.set("n", "<leader>Lw", function()
      -- Lowercase name rule across the project. quickfix is left to the
      -- compiler pass below, which is about to claim the list.
      require("andrew.fortran.case").check_workspace(function(count, files)
        if count > 0 then
          vim.notify(
            string.format("Fortran case: %d name(s) to lowercase in %d file(s)", count, files),
            vim.log.levels.WARN
          )
        end
      end, { quickfix = false })

      local client = fortran_compiler(0)
      if not client then
        return
      end
      local root = client.root_dir or vim.fn.getcwd()
      local dir = vim.fn.isdirectory(root .. "/code") == 1 and root .. "/code" or root

      local files = {} ---@type string[]
      for _, ext in ipairs({ "f90", "F90", "f95", "f03", "f08" }) do
        vim.list_extend(files, vim.fn.globpath(dir, "*." .. ext, false, true))
      end
      if #files == 0 then
        vim.notify("No Fortran files found in " .. dir, vim.log.levels.WARN)
        return
      end

      local ns = vim.lsp.diagnostic.get_namespace(client.id)
      local bufs, pending, remaining = {}, {}, #files ---@type integer[], table<string, integer>, integer
      for _, file in ipairs(files) do
        local buf = vim.fn.bufadd(file)
        bufs[#bufs + 1] = buf
        pending[vim.uri_from_bufnr(buf)] = buf
      end

      vim.api.nvim_clear_autocmds({ group = workspace_group })
      vim.api.nvim_create_autocmd("User", {
        group = workspace_group,
        pattern = "FortranCompilerChecked",
        callback = function(ev)
          local uri = ev.data and ev.data.uri
          if not (uri and pending[uri]) then
            return
          end
          pending[uri] = nil
          remaining = remaining - 1
          if remaining > 0 then
            return
          end
          vim.api.nvim_clear_autocmds({ group = workspace_group })
          local items, errors, warnings = {}, 0, 0
          for _, buf in ipairs(bufs) do
            local diags = vim.diagnostic.get(buf, { namespace = ns })
            for _, d in ipairs(diags) do
              errors = errors + (d.severity == vim.diagnostic.severity.ERROR and 1 or 0)
              warnings = warnings + (d.severity == vim.diagnostic.severity.WARN and 1 or 0)
            end
            vim.list_extend(items, vim.diagnostic.toqflist(diags))
          end
          vim.fn.setqflist({}, " ", { title = "fortran_compiler: " .. dir, items = items })
          if #items > 0 then
            vim.cmd("copen")
            vim.notify(
              string.format("Workspace: %d errors, %d warnings", errors, warnings),
              vim.log.levels.WARN
            )
          else
            vim.notify("No issues found in workspace", vim.log.levels.INFO)
          end
        end,
      })

      for _, buf in ipairs(bufs) do
        if client.attached_buffers[buf] then
          recompile(client, buf)
        else
          if not vim.api.nvim_buf_is_loaded(buf) then
            workspace_bufs[buf] = true
          end
          -- Reads it and sets its filetype; the servers attach on FileType.
          vim.fn.bufload(buf)
        end
      end
      vim.notify("Compiling " .. #files .. " Fortran files with fortran_compiler...")
    end, { desc = "Lint: Compile every Fortran file in the project" })

    -- Wipe the files <leader>Lw opened (unless shown or modified): their
    -- diagnostics go with them.
    keymap.set("n", "<leader>LW", function()
      vim.api.nvim_clear_autocmds({ group = workspace_group })
      for buf in pairs(workspace_bufs) do
        if
          vim.api.nvim_buf_is_valid(buf)
          and vim.fn.bufwinid(buf) == -1
          and not vim.bo[buf].modified
        then
          vim.api.nvim_buf_delete(buf, {})
        end
        workspace_bufs[buf] = nil
      end
      vim.fn.setqflist({})
      vim.notify("Workspace diagnostics cleared", vim.log.levels.INFO)
    end, { desc = "Lint: Clear workspace diagnostics" })

    -- =============================================================================
    -- Fortran Case Rule
    -- =============================================================================
    -- House style: lowercase. fortitude (S233, MOD021) checks keywords,
    -- literals and relational operators; andrew.fortran.case checks the rest
    -- -- intrinsics, project procedures, unit names, `.and.`-style operators --
    -- and owns its own diagnostic namespace; these are the Lint-group front
    -- doors for it.
    -- The workspace FIX is deliberately command-only (:FortranCaseFix
    -- workspace) -- it rewrites every file in the project, and files that are
    -- not open in a buffer get no undo history.

    keymap.set("n", "<leader>Lc", function()
      require("andrew.fortran.case").check(0, function(count)
        vim.notify(
          count == 0 and "Fortran case: clean"
            or string.format("Fortran case: %d name(s) to lowercase", count)
        )
      end)
    end, { desc = "Lint: Check Fortran name case" })

    keymap.set("n", "<leader>LC", function()
      require("andrew.fortran.case").fix(0, function(count)
        vim.notify(string.format("Fortran case: lowercased %d name(s)", count))
      end)
    end, { desc = "Lint: Fix Fortran name case (buffer)" })

    keymap.set("n", "<leader>Lt", function()
      vim.cmd("FortranCaseToggle")
    end, { desc = "Lint: Toggle Fortran case check" })

    -- =============================================================================
    -- ftnchek: cross-file argument and COMMON-layout checking
    -- =============================================================================
    -- The one class of Fortran bug nothing else here can see. gfortran
    -- compiles a file at a time and fortls never compares a call against its
    -- callee, so a CALL with the wrong argument count and a COMMON block laid
    -- out differently in two files are both invisible. ftnchek reads the whole
    -- program at once and finds them.
    --
    -- Project-wide and slow-ish, so it is a deliberate keypress, never an
    -- autocmd. It is also a FORTRAN 77 tool -- see the header of
    -- andrew.fortran.ftnchek for why it is pointed only at fixed-form sources.

    keymap.set("n", "<leader>Lk", function()
      require("andrew.fortran.ftnchek").check()
    end, { desc = "Lint: ftnchek project (args + COMMON layout)" })

    keymap.set("n", "<leader>LK", function()
      require("andrew.fortran.ftnchek").clear()
      vim.notify("ftnchek diagnostics cleared", vim.log.levels.INFO)
    end, { desc = "Lint: Clear ftnchek diagnostics" })

    vim.api.nvim_create_user_command("FortranCheck", function(o)
      require("andrew.fortran.ftnchek").check({
        root = o.args ~= "" and vim.fn.fnamemodify(o.args, ":p") or nil,
      })
    end, {
      nargs = "?",
      complete = "dir",
      desc = "ftnchek: cross-file argument and COMMON-layout check",
    })

    vim.api.nvim_create_user_command("FortranCheckClear", function()
      require("andrew.fortran.ftnchek").clear()
    end, { desc = "ftnchek: clear diagnostics" })

    -- =============================================================================
    -- MPI include discovery
    -- =============================================================================
    --
    -- Worth being able to see: fortls (lsp/lspconfig.lua) gets these
    -- directories as --include_dirs, and without them resolves none of the
    -- names mpif.h declares. The fortran_compiler server needs none of this:
    -- the mpifort wrapper it compiles with supplies mpif.h itself.

    vim.api.nvim_create_user_command("FortranMpiStatus", function()
      local mpi = require("andrew.fortran.mpi")
      local dirs = mpi.include_dirs()
      local lines = { "MPI include discovery", "" }
      if #dirs == 0 then
        lines[#lines + 1] = "  No mpif.h found."
        lines[#lines + 1] = ""
        lines[#lines + 1] = "  fortls resolves none of the names a file"
        lines[#lines + 1] = "  gets from INCLUDE 'mpif.h'."
        lines[#lines + 1] = ""
        lines[#lines + 1] = "  Set vim.g.fortran_mpi_include_dirs = { '/path/to/include' }"
        lines[#lines + 1] = "  or install an MPI providing mpif.h."
      else
        for _, d in ipairs(dirs) do
          lines[#lines + 1] = "  " .. d .. "/mpif.h"
        end
      end
      lines[#lines + 1] = ""
      lines[#lines + 1] = "Searched " .. #mpi.candidates() .. " candidate directories."
      vim.notify(table.concat(lines, "\n"), vim.log.levels.INFO)
    end, { desc = "MPI: show the discovered mpif.h include path" })

    vim.api.nvim_create_user_command("FortranMpiRescan", function()
      local mpi = require("andrew.fortran.mpi")
      mpi.invalidate()
      local dirs = mpi.include_dirs()
      if #dirs == 0 then
        vim.notify("MPI: still no mpif.h found", vim.log.levels.WARN)
      else
        vim.notify("MPI: using " .. dirs[1] .. "/mpif.h", vim.log.levels.INFO)
      end
      -- fortls reads its include dirs from the command line at startup, so a
      -- rescan only reaches it once the server is restarted.
    end, { desc = "MPI: re-run mpif.h discovery (restart LSP to reach fortls)" })
  end,
}
