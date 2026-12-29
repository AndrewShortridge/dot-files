"""The Session picker's Picker source over fake kitty OS windows and temporary Sessions, ssh config and project
folders: its rows, which are left out, their order, running each kind and its failures."""

from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from typing import Final

from float_fakes import ActionRunningBoss
from kitty_float.host import KittyInternalsMissing
from picker_fakes import (
    BareBoss,
    FakeChild,
    FakeKittyWindow,
    FakeTabManager,
    RemoteWindowsBoss,
    SessionsBoss,
    float_windows,
    kitty_tab,
)
from pickers.protocol import Field
from pickers.sessions import (
    TITLE,
    Places,
    SessionPicker,
    folders,
    project_name,
    project_roots,
    source,
)
from pickers.source import DeleteFailed, Opening, RunFailed

TARGET: Final = 1
"""The Target window: a shell in the plain OS window 10."""
PROJECT: Final = 2
"""nvim in OS window 20, of the project `open-project`."""
SIDEBAR: Final = 9
ERROR_TITLE: Final = f"{TITLE} failed"


class Disk:
    """A temporary home: a sessions dir holding `saved` (described) and `open-project`, an ssh config naming alpha and
    beta, and the project root `projects` holding the folder `tool` (and `saved`, which has a Session)."""

    def __init__(self, case: unittest.TestCase) -> None:
        self.home = Path(case.enterContext(tempfile.TemporaryDirectory()))
        self.sessions = self.home / "sessions"
        self.sessions.mkdir()
        (self.sessions / "saved.conf").write_text("# Description: saved today\n# by ksession\n\nnew_tab\n")
        (self.sessions / "open-project.conf").write_text("new_tab\n")
        (self.sessions / ".hidden.conf").write_text("new_tab\n")
        (self.sessions / "saved.gen-1.state").mkdir()
        self.ssh_config = self.home / "ssh_config"
        self.ssh_config.write_text("Host alpha\nHost beta *.example\n")
        self.root = self.home / "projects"
        for folder in ("tool", "saved", ".git"):
            (self.root / folder).mkdir(parents=True)
        (self.root / "notes.txt").write_text("")
        self.ksession = self.home / "bin" / "ksession"
        self.places = Places(self.home, self.sessions, self.ssh_config, (self.root,), self.ksession)

    def install_ksession(self) -> None:
        self.ksession.parent.mkdir()
        self.ksession.write_text("#!/bin/sh\n")
        self.ksession.chmod(stat.S_IRWXU)


def kitty(*extra: FakeTabManager) -> SessionsBoss:
    """Two OS windows: the plain one holding the Target window beside the Sidebar dock, focused just now, and the
    project `open-project`'s, focused before; then `extra`."""
    target = FakeKittyWindow(TARGET, "", 50.0, "zsh", FakeChild("/home/user/src"))
    sidebar = FakeKittyWindow(SIDEBAR, "", 99.0, "sidebar")
    plain = kitty_tab(target, title="zsh", active=TARGET, docks=(sidebar,))
    project = kitty_tab(FakeKittyWindow(PROJECT, "", 40.0, "nvim"), title="nvim", active=PROJECT)
    managers = [
        FakeTabManager([plain], plain, 10),
        FakeTabManager([project], project, 20, "kitty-project-open-project"),
        *extra,
    ]
    return SessionsBoss(float_windows(TARGET, PROJECT, SIDEBAR), tab_managers=managers)


def kinds(picker: SessionPicker) -> list[tuple[str, str]]:
    """Each row's title and the kind its category cell names."""
    return [(row.title, row.cells[0].text) for row in picker.rows()]


class RowsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.disk = Disk(self)

    def picker(self, boss: SessionsBoss | None = None, ranks: dict[str, int] | None = None) -> SessionPicker:
        return SessionPicker(boss or kitty(), TARGET, self.disk.places, ranks or {})

    def test_the_os_windows_then_the_sessions_ssh_hosts_and_folders_not_open_each_with_its_kind(self) -> None:
        self.assertEqual(
            kinds(self.picker()),
            [
                ("open-project", "Window"),
                ("zsh", "Window"),
                ("saved", "Session"),
                ("alpha", "SSH"),
                ("beta", "SSH"),
                ("tool", "Folder"),
            ],
        )
        self.assertEqual(self.picker().rows()[2].cells, (Field("Session", search=True),), "the kind is searched")

    def test_a_session_host_or_folder_whose_os_window_is_open_is_listed_as_that_window_only(self) -> None:
        opened = (
            kitty_tab(FakeKittyWindow(3, "", 1.0, "ssh"), active=3),
            kitty_tab(FakeKittyWindow(4, "", 2.0, "zsh"), active=4),
            kitty_tab(FakeKittyWindow(5, "", 3.0, "zsh"), active=5),
        )
        boss = kitty(
            FakeTabManager([opened[0]], opened[0], 30, "kitty-project-ssh-alpha"),
            FakeTabManager([opened[1]], opened[1], 40, "kitty-project-tool"),
            FakeTabManager([opened[2]], opened[2], 50, "kitty-project-saved"),
        )
        self.assertEqual(
            kinds(self.picker(boss)),
            [
                ("open-project", "Window"),
                ("saved", "Window"),
                ("tool", "Window"),
                ("ssh-alpha", "Window"),
                ("zsh", "Window"),
                ("beta", "SSH"),
            ],
        )

    def test_a_window_row_names_its_os_window_tabs_and_shown_cwd(self) -> None:
        rows = self.picker().rows()
        self.assertEqual(rows[1].footer, (Field("OS window 10"), Field("1 tab"), Field("/home/user/src")))

    def test_a_window_whose_sidebar_is_focused_is_titled_by_its_last_focused_other_window(self) -> None:
        sidebar = FakeKittyWindow(SIDEBAR, "", 99.0, "sidebar")
        shell, editor = FakeKittyWindow(3, "", 1.0, "zsh"), FakeKittyWindow(4, "", 2.0, "nvim")
        tab = kitty_tab(shell, editor, title="t", docks=(sidebar,))
        tab.active_window = sidebar
        picker = self.picker(kitty(FakeTabManager([tab], tab, 30)))
        self.assertIn(("nvim", "Window"), kinds(picker))

    def test_a_session_row_shows_its_description_and_file(self) -> None:
        rows = {row.title: row for row in self.picker().rows()}
        self.assertEqual(rows["saved"].footer, (Field("saved today"), Field("~/sessions/saved.conf")))
        self.assertEqual(rows["alpha"].footer, (Field("ssh alpha"),))
        self.assertEqual(rows["tool"].footer, (Field("~/projects/tool"),))

    def test_rows_run_before_come_first_most_frecent_first_the_rest_in_kind_order(self) -> None:
        picker = self.picker(ranks={"tool": 2, "ssh-beta": 3, "open-project": 1, "gone": 4})
        self.assertEqual(
            [(row.title, row.frecency) for row in picker.rows()],
            [("beta", 3), ("tool", 2), ("open-project", 1), ("zsh", 0), ("saved", 0), ("alpha", 0)],
        )

    def test_each_row_is_recorded_under_its_key_and_a_window_of_no_project_not_at_all(self) -> None:
        picker = self.picker()
        self.assertEqual(
            [picker.usage_key(row) for row in range(len(picker.rows()))],
            ["open-project", None, "saved", "ssh-alpha", "ssh-beta", "tool"],
        )

    def test_missing_places_list_only_the_os_windows(self) -> None:
        missing = self.disk.home / "missing"
        places = Places(missing, missing / "sessions", missing / "config", (missing,), missing / "ksession")
        picker = SessionPicker(kitty(), TARGET, places, {})
        self.assertEqual(kinds(picker), [("open-project", "Window"), ("zsh", "Window")])


class FoldersTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def roots(self, layout: dict[str, tuple[str, ...]]) -> list[Path]:
        roots: list[Path] = []
        for root, names in layout.items():
            for name in names:
                (self.home / root / name).mkdir(parents=True)
            roots.append(self.home / root)
        return roots

    def test_a_name_repeated_in_a_later_root_is_keyed_by_that_roots_name_and_left_out_if_that_repeats(self) -> None:
        roots = self.roots({"a/work": ("tool", "work-tool"), "b/work": ("tool",), "c/other": ("tool", "app")})
        listed = [(entry.key, entry.path) for entry in folders(roots, lambda _key: False)]
        self.assertEqual(
            listed,
            [
                ("tool", roots[0] / "tool"),
                ("work-tool", roots[0] / "work-tool"),
                ("app", roots[2] / "app"),
                ("other-tool", roots[2] / "tool"),
            ],
        )

    def test_a_taken_key_is_left_out_and_a_symlinked_folder_listed(self) -> None:
        (root,) = self.roots({"r": ("saved", "tool")})
        (root / "linked").symlink_to(root / "tool")
        self.assertEqual([entry.key for entry in folders([root], lambda key: key == "saved")], ["linked", "tool"])

    def test_the_roots_default_under_home_and_an_empty_variable_has_none(self) -> None:
        home = Path("/home/user")
        default = (home / "Desktop" / "Personal-Projects", home / "Desktop")
        self.assertEqual(project_roots({}, home), default)
        self.assertEqual(project_roots({"KSESSION_PROJECT_ROOTS": ""}, home), ())
        self.assertEqual(project_roots({"KSESSION_PROJECT_ROOTS": "/a::/b"}, home), (Path("/a"), Path("/b")))

    def test_only_a_kitty_project_class_names_a_project(self) -> None:
        self.assertEqual(project_name("kitty-project-helix-dev"), "helix-dev")
        self.assertIsNone(project_name("kitty"))
        self.assertIsNone(project_name("kitty-project-"))


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        self.disk = Disk(self)
        self.boss = kitty()
        self.errors = ActionRunningBoss(float_windows(TARGET))
        """kitty's Boss as the launcher hands it to a run: kitty's error window."""
        self.picker = SessionPicker(self.boss, TARGET, self.disk.places, {})
        self.rows = {row.title: index for index, row in enumerate(self.picker.rows())}

    def run_row(self, title: str) -> None:
        self.picker.run(self.errors, self.errors.window_id_map[TARGET], self.rows[title])

    def test_a_window_row_focuses_its_os_windows_shown_window_raising_it(self) -> None:
        self.run_row("open-project")
        self.assertEqual(self.boss.log, [("focus", PROJECT, True)])

    def test_an_os_window_closed_while_the_picker_was_open_is_gone(self) -> None:
        del self.boss.tab_managers[1]
        with self.assertRaisesRegex(RunFailed, "^OS window 20 is gone$"):
            self.run_row("open-project")
        self.assertEqual(self.boss.log, [])

    def test_an_os_window_whose_window_closed_is_gone(self) -> None:
        del self.boss.window_id_map[PROJECT]
        with self.assertRaisesRegex(RunFailed, "^OS window 20 is gone$"):
            self.run_row("open-project")

    def test_a_session_row_restores_it_in_the_background_and_shows_nothing_when_that_succeeds(self) -> None:
        self.disk.install_ksession()
        self.run_row("saved")
        self.assertEqual(self.boss.log, [("background", str(self.disk.ksession), "restore", "saved")])
        (background,) = self.boss.background
        assert background.notify_on_death is not None and background.stdout is not None
        self.assertEqual(background.stdout, background.stderr)
        background.notify_on_death(0, None)
        self.assertEqual(self.errors.errors, [])
        with self.assertRaises(OSError, msg="the output file is closed"):
            os.fstat(background.stdout)

    def test_a_failed_restore_shows_its_exit_code_and_output_in_kittys_error_window(self) -> None:
        self.disk.install_ksession()
        self.run_row("saved")
        (background,) = self.boss.background
        assert background.notify_on_death is not None and background.stdout is not None
        os.write(background.stdout, b"error: no session named saved\n")
        background.notify_on_death(1 << 8, None)  # exited with 1, as waitpid reports it
        message = "ksession restore saved failed (exit 1):\nerror: no session named saved"
        self.assertEqual(self.errors.errors, [(ERROR_TITLE, message)])

    def test_a_restore_that_cannot_start_says_why(self) -> None:
        self.disk.install_ksession()
        self.run_row("saved")
        (background,) = self.boss.background
        assert background.notify_on_death is not None
        background.notify_on_death(-1, PermissionError("denied"))
        self.assertEqual(self.errors.errors, [(ERROR_TITLE, "ksession restore saved could not start: denied")])

    def test_a_missing_ksession_binary_fails_the_run_and_starts_nothing(self) -> None:
        with self.assertRaisesRegex(RunFailed, f"the ksession binary {self.disk.ksession} is missing"):
            self.run_row("saved")
        self.assertEqual(self.boss.log, [])

    def test_an_ssh_row_opens_an_os_window_of_its_class_running_ssh(self) -> None:
        self.run_row("beta")
        launch = ("launch", "--type=os-window", "--os-window-class=kitty-project-ssh-beta", "--title=ssh-beta")
        self.assertEqual(self.boss.log, [("remote", *launch, "ssh", "beta")])

    def test_a_folder_row_opens_an_os_window_of_its_class_in_it(self) -> None:
        self.run_row("tool")
        launch = ("launch", "--type=os-window", "--os-window-class=kitty-project-tool")
        self.assertEqual(self.boss.log, [("remote", *launch, f"--cwd={self.disk.root / 'tool'}")])

    def test_a_folder_removed_while_the_picker_was_open_is_gone(self) -> None:
        (self.disk.root / "tool").rmdir()
        with self.assertRaisesRegex(RunFailed, f"^folder {self.disk.root / 'tool'} is gone$"):
            self.run_row("tool")
        self.assertEqual(self.boss.log, [])


class DeleteTest(unittest.TestCase):
    """`ctrl+d` on each kind of row."""

    def setUp(self) -> None:
        self.disk = Disk(self)
        self.boss = kitty()
        self.errors = ActionRunningBoss(float_windows(TARGET))
        """kitty's Boss as the launcher hands it to a delete: kitty's error window."""
        self.picker = SessionPicker(self.boss, TARGET, self.disk.places, {})
        self.rows = {row.title: index for index, row in enumerate(self.picker.rows())}

    def delete(self, title: str) -> None:
        self.picker.delete(self.errors, self.rows[title])

    def test_a_window_row_closes_its_os_window_not_the_target_windows(self) -> None:
        self.delete("open-project")
        self.assertEqual(self.boss.log, [("close-os-window", 20)])

    def test_an_os_window_already_closed_is_left_alone(self) -> None:
        del self.boss.tab_managers[1]
        self.delete("open-project")
        self.assertEqual(self.boss.log, [])

    def test_a_session_row_runs_ksession_rm_in_the_background_and_shows_nothing_when_that_succeeds(self) -> None:
        self.disk.install_ksession()
        self.delete("saved")
        self.assertEqual(self.boss.log, [("background", str(self.disk.ksession), "rm", "saved")])
        (background,) = self.boss.background
        assert background.notify_on_death is not None
        background.notify_on_death(0, None)
        self.assertEqual(self.errors.errors, [])

    def test_a_failed_ksession_rm_shows_its_exit_code_and_output_in_kittys_error_window(self) -> None:
        self.disk.install_ksession()
        self.delete("saved")
        (background,) = self.boss.background
        assert background.notify_on_death is not None and background.stdout is not None
        os.write(background.stdout, b"error: invalid session name\n")
        background.notify_on_death(1 << 8, None)  # exited with 1, as waitpid reports it
        message = "ksession rm saved failed (exit 1):\nerror: invalid session name"
        self.assertEqual(self.errors.errors, [(ERROR_TITLE, message)])

    def test_a_missing_ksession_binary_fails_the_delete_and_starts_nothing(self) -> None:
        with self.assertRaisesRegex(DeleteFailed, f"the ksession binary {self.disk.ksession} is missing"):
            self.delete("saved")
        self.assertEqual(self.boss.log, [])

    def test_an_ssh_or_folder_row_touches_neither_the_disk_nor_kitty(self) -> None:
        before = on_disk(self.disk.home)
        self.delete("alpha")
        self.delete("tool")
        self.assertEqual(on_disk(self.disk.home), before)
        self.assertEqual(self.boss.log, [])


def on_disk(root: Path) -> list[str]:
    """The names of everything under `root`, sorted."""
    return sorted(path.name for path in root.rglob("*"))


class SourceTest(unittest.TestCase):
    def test_a_boss_that_cannot_run_a_background_process_or_close_an_os_window_is_missing_them(self) -> None:
        missing = "`Boss.run_background_process, Boss.mark_os_window_for_close`"
        with self.assertRaisesRegex(KittyInternalsMissing, missing):
            source(Opening(RemoteWindowsBoss({}), TARGET, {}))

    def test_a_boss_lacking_everything_names_all_of_it(self) -> None:
        names = "all_tab_managers.*set_active_window.*call_remote_control.*mark_os_window_for_close"
        with self.assertRaisesRegex(KittyInternalsMissing, names):
            source(Opening(BareBoss(), TARGET, {}))


if __name__ == "__main__":
    unittest.main()
