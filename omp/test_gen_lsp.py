"""test_gen_lsp.py -- lsp.json is current and maps languages.toml the way Helix reads it.

Checks the generated omp LSP config (lsp.json, written by gen-lsp.py) against
the live ~/.config/helix/languages.toml, the built-in languages.toml of the
installed hx and the installed omp binary, plus the mapping rules on small
synthetic inputs. lsp.json is not tracked: gen-lsp.py writes this machine's.

Run: cd ~/dot-files/dot-files/omp && python3 -m unittest test_gen_lsp

Discriminating power (each was reintroduced and seen to fail):
  * languages.toml or omp changed without rerunning gen-lsp.py -> test_lsp_json_is_current
  * a server command left bare (generation refuses it)          -> every LiveConfig test errors
  * a server command pointing at a missing binary               -> test_commands_are_pinned
  * a Fortran server dropped or made primary over fortls         -> test_fortran_runs_four_servers
  * servers shared by fortran and fortran-fixed given one entry (omp then
    sends "plaintext" or "fortran" for .f, never fortran_fixed)   -> test_fixed_form_fortran_gets_its_language_id
  * only a language's first file type checked for omp's languageId
    (.es6/.pac/jakefile sent as plaintext, tsls never answers)     -> test_no_file_type_is_sent_as_plaintext,
                                                                    test_language_id_per_file_type
  * pyright/pylsp left running beside ty, ruff and basedpyright   -> test_python_servers
  * settings emitted as plain `config` (omp looks sections up as one key, so
    basedpyright's "basedpyright.analysis" pull got null)         -> test_python_servers
  * `*Name` globs dropped, `{a,b}` globs emitted verbatim          -> test_globs
  * user config deep-merged into the built-in one (Helix replaces it),
    `environment` / `required-root-patterns` ignored, a built-in that also
    serves other languages disabled outright                     -> test_mapping_rules
  * a built-in left on where Helix runs another program, or for a
    `language-servers = []` language                              -> test_builtins_run_only_where_helix_runs_them
  * the built-in languages.toml read out of hx cut short, or read on into
    the constant after it                                          -> BuiltinLanguages
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
import tomllib
import unittest
from pathlib import Path
from typing import Any, override

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("gen_lsp", HERE / "gen-lsp.py")
assert _spec is not None and _spec.loader is not None
gen_lsp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen_lsp)

FORTRAN = ["fortls", "fortran-extras", "fortitude", "fortran-compiler"]


def live_config() -> dict[str, Any]:
  return gen_lsp.generate(
    gen_lsp.USER_LANGUAGES, gen_lsp.BUILTIN_LANGUAGES, gen_lsp.OMP_BINARY
  )


class LiveConfig(unittest.TestCase):
  @classmethod
  @override
  def setUpClass(cls) -> None:
    cls.config = live_config()
    cls.servers = cls.config["servers"]
    _, cls.extension_ids = gen_lsp.omp_tables(gen_lsp.OMP_BINARY)

  def test_lsp_json_is_current(self) -> None:
    self.assertEqual(
      gen_lsp.OUTPUT.read_text(),
      gen_lsp.render(self.config),
      "lsp.json is stale: run python3 ~/dot-files/dot-files/omp/gen-lsp.py",
    )

  def test_commands_are_pinned(self) -> None:
    for name, server in self.servers.items():
      if "command" not in server:
        continue
      with self.subTest(server=name):
        command = Path(server["command"])
        self.assertTrue(command.is_absolute(), command)
        self.assertTrue(os.access(command, os.X_OK), f"{command} is not executable")

  def test_no_file_type_is_sent_as_plaintext(self) -> None:
    for name, server in self.servers.items():
      if "command" not in server or "languageId" in server:
        continue
      for file_type in server["fileTypes"]:
        example = f"file{file_type}" if file_type.startswith(".") else file_type
        with self.subTest(server=name, file_type=file_type):
          self.assertNotEqual(
            gen_lsp.omp_language_id(example, self.extension_ids), "plaintext"
          )

  def test_javascript_file_types_get_their_language_id(self) -> None:
    for name in ("typescript-language-server", "vscode-eslint-language-server"):
      odd = self.servers[f"{name}@javascript"]
      self.assertEqual(odd["languageId"], "javascript")
      self.assertLessEqual(
        {".es6", ".pac", ".rules", "jakefile", ".node_repl_history"},
        set(odd["fileTypes"]),
      )
      # Glimmer files get neither: their <template> is not JavaScript.
      self.assertNotIn(".gjs", odd["fileTypes"])
      self.assertNotIn(f"{name}@gts", self.servers)
      # .js stays in the main process, where omp infers "javascript" itself.
      self.assertIn(".js", self.servers[name]["fileTypes"])
      self.assertNotIn("languageId", self.servers[name])

  def test_c_headers_are_cpp_as_in_helix(self) -> None:
    self.assertEqual(self.servers["clangd@cpp"]["languageId"], "cpp")
    self.assertIn(".h", self.servers["clangd@cpp"]["fileTypes"])
    self.assertNotIn(".h", self.servers["clangd"]["fileTypes"])

  def test_fortran_runs_four_servers(self) -> None:
    fortran = [
      name
      for name, server in self.servers.items()
      if ".f90" in server.get("fileTypes", [])
    ]
    self.assertEqual(fortran, FORTRAN)
    self.assertEqual(
      [self.servers[name]["isLinter"] for name in FORTRAN], [False, True, True, True]
    )
    self.assertEqual(
      {self.servers[name]["languageId"] for name in FORTRAN}, {"fortran"}
    )
    self.assertIn("masks variable in parent scope", self.servers["fortls"]["args"])
    self.assertEqual(self.servers["fortran-extras"]["initOptions"]["fortls"], True)

  def test_fixed_form_fortran_gets_its_language_id(self) -> None:
    # omp would send "plaintext" for .f, and fortran-extras ignores a document
    # whose languageId is not a Fortran one.
    fixed = {
      name: server
      for name, server in self.servers.items()
      if ".f" in server.get("fileTypes", [])
    }
    self.assertEqual(
      list(fixed),
      [
        "fortls@fortran-fixed",
        "fortran-extras@fortran-fixed",
        "fortran-compiler@fortran-fixed",
      ],
    )
    self.assertEqual(
      {server["languageId"] for server in fixed.values()}, {"fortran_fixed"}
    )
    self.assertEqual(
      fixed["fortls@fortran-fixed"]["args"], self.servers["fortls"]["args"]
    )

  def test_python_servers(self) -> None:
    for name in ("pyright", "pylsp"):
      self.assertEqual(self.servers[name], {"disabled": True}, name)
    self.assertFalse(self.servers["ty"]["isLinter"])
    self.assertTrue(self.servers["ruff"]["isLinter"])
    self.assertTrue(self.servers["basedpyright"]["isLinter"])
    self.assertEqual(
      self.servers["ty"]["command"], str(Path.home() / ".local/share/nvim/mason/bin/ty")
    )
    self.assertIn("SConstruct", self.servers["ty"]["fileTypes"])
    analysis = self.servers["basedpyright"]["settings"]["basedpyright.analysis"]
    self.assertEqual(analysis["typeCheckingMode"], "off")
    self.assertEqual(
      analysis["diagnosticSeverityOverrides"]["reportMatchNotExhaustive"], "error"
    )
    # The rule set lives in ~/.config/ruff/ruff.toml (a project's own config
    # replaces it); the editor settings hold only what must survive a project's.
    self.assertEqual(
      self.servers["ruff"]["initOptions"]["settings"],
      {
        "configurationPreference": "editorFirst",
        "showSyntaxErrors": False,
        "lint": {"ignore": ["F821", "F841"]},
      },
    )


BUILTIN = """# Language support configuration.
[language-server.alpha]
command = "/bin/alpha"
config = { builtin = true, keep = { a = 1 } }

[language-server.wide]
command = "/usr/bin/wide"

[language-server.muter]
command = "/usr/bin/muter"

[[language]]
name = "alpha"
file-types = ["al", { glob = "Alphafile" }, { glob = "*.alx" }, { glob = "dir/*.al" }]
roots = ["alpha.toml"]
language-servers = ["alpha"]

[[language]]
name = "other"
file-types = ["other"]
language-servers = ["wide"]

[[language]]
name = "mute"
file-types = ["mu"]
language-servers = ["muter"]

[[language]]
name = "gamma"
file-types = [
  "gm",
  "gm.old",
  { glob = "*Gammafile" },
  { glob = "{a,b}gamma.json" },
  { glob = ".gm.in" },
  { glob = "*.gm.src" },
  { glob = "Gfile.*" },
  { glob = "gm/*" },
]
language-servers = ["delta"]
"""

USER = """
[language-server.alpha]
command = "/bin/alpha"
environment = { ALPHA_MODE = "strict" }
required-root-patterns = ["alpha.toml"]

[language-server.alpha.config.keep]
b = 2

[language-server.beta]
command = "/bin/beta"
args = ["serve"]

[language-server.delta]
command = "/bin/delta"

[[language]]
name = "alpha"
language-servers = ["alpha", { name = "beta", only-features = ["diagnostics"] }]

[[language]]
name = "alpha-fixed"
language-id = "alpha_fixed"
file-types = ["alf", "al"]
language-servers = ["alpha"]

[[language]]
name = "mute"
language-servers = []
"""

OMP_BUNDLE = b"""junk
// packages/coding-agent/src/lsp/defaults.json
var Xy = {
  "alpha-builtin": {
    command: "alpha-ls",
    fileTypes: [".al"],
    rootMarkers: [".git"]
  },
  wide: {
    command: "wide",
    fileTypes: [".al", ".other"],
    rootMarkers: [".git"]
  },
  stray: {
    command: "stray",
    fileTypes: [".other"],
    rootMarkers: [".git"]
  },
  muter: {
    command: "muter",
    fileTypes: [".mu"],
    rootMarkers: [".git"]
  },
  beta: {
    command: "beta",
    fileTypes: [".al"],
    rootMarkers: [".git"],
    settings: {
      kept: true
    }
  }
};
// packages/coding-agent/src/utils/lang-from-path.ts
import * as l from "path";
var a = {
  al: ["alpha", "alpha"],
  gm: ["gamma", "gamma"],
  json: ["json", "json"],
  ts: ["typescript", "typescript"]
};
more junk
"""


class MappingRules(unittest.TestCase):
  def generate(self, user: str = USER) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
      paths = [Path(tmp, name) for name in ("user.toml", "builtin.toml", "omp")]
      paths[0].write_text(user)
      paths[1].write_text(BUILTIN)
      paths[2].write_bytes(OMP_BUNDLE)
      return gen_lsp.generate(*paths)["servers"]

  def test_mapping_rules(self) -> None:
    servers = self.generate()
    alpha, beta = servers["alpha"], servers["beta"]
    # Helix merges the user file at depth 3: `config` is replaced, not merged.
    self.assertEqual(alpha["initOptions"], {"keep": {"b": 2}})
    self.assertEqual(alpha["settings"], {"": {"keep": {"b": 2}}, "keep": {"b": 2}})
    self.assertEqual(
      (alpha["command"], alpha["args"]),
      ("/usr/bin/env", ["ALPHA_MODE=strict", "/bin/alpha"]),
    )
    self.assertEqual(alpha["rootMarkers"], ["alpha.toml"])
    self.assertFalse(alpha["isLinter"])
    self.assertTrue(beta["isLinter"])
    # omp roots every server at its cwd: "." lets it serve every file it handles.
    self.assertEqual(beta["rootMarkers"], ["."])
    # Same-named built-ins are overridden, so settings and initOptions are always set.
    self.assertEqual((beta["initOptions"], beta["settings"]), ({}, {}))

  def test_language_id_per_file_type(self) -> None:
    servers = self.generate()
    # omp infers "alpha" from .al only: Alphafile and .alx need the id set, and
    # alpha-fixed's .alf its own; .al stays with the language listing it first.
    self.assertEqual(servers["alpha"]["fileTypes"], [".al"])
    self.assertNotIn("languageId", servers["alpha"])
    odd = servers["alpha@alpha"]
    self.assertEqual(
      (odd["languageId"], odd["fileTypes"]), ("alpha", ["Alphafile", ".alx"])
    )
    fixed = servers["alpha@alpha-fixed"]
    self.assertEqual(
      (fixed["languageId"], fixed["fileTypes"]), ("alpha_fixed", [".alf"])
    )
    self.assertEqual(
      (fixed["command"], fixed["initOptions"]),
      (servers["alpha"]["command"], {"keep": {"b": 2}}),
    )
    # A server of one language id carries it for every file type.
    self.assertEqual(
      (servers["beta"]["languageId"], servers["beta"]["fileTypes"]),
      ("alpha", [".al", "Alphafile", ".alx"]),
    )

  def test_globs(self) -> None:
    # gamma keeps Helix's built-in server list, which names the user's delta.
    delta = self.generate()["delta"]
    self.assertEqual(delta["languageId"], "gamma")
    self.assertFalse(delta["isLinter"])
    # `*Name` -> Name, `{a,b}` expanded, a dotted plain glob is a file name as
    # in Helix; `*.gm.src`, `Gfile.*`, `gm/*` and the extension "gm.old"
    # (Helix never matches an extension holding a dot) have no omp form.
    self.assertEqual(
      delta["fileTypes"], [".gm", "Gammafile", "agamma.json", "bgamma.json", ".gm.in"]
    )

  def test_builtins_run_only_where_helix_runs_them(self) -> None:
    servers = self.generate()
    # Covered by the generated alpha entry.
    self.assertEqual(servers["alpha-builtin"], {"disabled": True})
    # Helix runs wide for .other, and stray nowhere.
    self.assertEqual(servers["wide"], {"fileTypes": [".other"]})
    self.assertEqual(servers["stray"], {"disabled": True})
    # `language-servers = []` runs no server, built-in or not ...
    self.assertEqual(servers["muter"], {"disabled": True})
    # ... while a language left to Helix's defaults keeps the built-in.
    self.assertNotIn(
      "muter",
      self.generate(
        USER.replace('name = "mute"\nlanguage-servers = []', 'name = "mute"')
      ),
    )

  def test_bare_command_is_rejected(self) -> None:
    with self.assertRaisesRegex(gen_lsp.ConfigError, "not an absolute path"):
      self.generate(USER.replace('command = "/bin/beta"', 'command = "beta"'))


class BuiltinLanguages(unittest.TestCase):
  """Helix's built-in languages.toml as hx holds it: after other bytes, with
  the text of the next constant straight after its last line."""

  def read(self, after: bytes, before: bytes = b"\x7fELF\0code\0") -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
      binary = Path(tmp, "hx")
      binary.write_bytes(before + BUILTIN.encode() + after)
      return gen_lsp.builtin_languages(binary)

  def test_document_ends_where_the_next_constant_starts(self) -> None:
    self.assertEqual(
      self.read(b"languages.toml# icons.toml\n[extension]\nrs = 1\n\0more"),
      tomllib.loads(BUILTIN),
    )

  def test_the_file_itself_is_read_whole(self) -> None:
    self.assertEqual(self.read(b"", before=b""), tomllib.loads(BUILTIN))

  def test_a_broken_file_is_not_cut_short(self) -> None:
    with self.assertRaisesRegex(gen_lsp.ConfigError, "built-in languages.toml"):
      self.read(b"not toml\n[language-server.late]\n", before=b"")

  def test_toml_of_another_file_after_it_is_refused(self) -> None:
    with self.assertRaisesRegex(gen_lsp.ConfigError, "extension"):
      self.read(b"# icons.toml\n[extension]\nrs = 1\nnot toml\0")

  def test_a_binary_without_the_file_is_refused(self) -> None:
    with (
      tempfile.TemporaryDirectory() as tmp,
      self.assertRaisesRegex(gen_lsp.ConfigError, "not found"),
    ):
      binary = Path(tmp, "hx")
      binary.write_bytes(b"\x7fELF\0[language-server.alpha]\n\0")
      gen_lsp.builtin_languages(binary)


if __name__ == "__main__":
  unittest.main()
