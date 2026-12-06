"""Create use case: the name conversation and what it asks of kitty."""

from __future__ import annotations

import unittest
from collections.abc import Iterable
from dataclasses import dataclass, field

from kitty_workspaces.create import NAME_QUESTION, create
from kitty_workspaces.fakes import FakeWorkspaces, snapshot

CWD = "/home/user/proj"
OVERLAY_ID = 5


@dataclass
class FakePrompt:
    """A user giving `answers` in turn (None: cancelling); records the conversation."""

    answers: Iterable[str | None]
    said: list[str] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        self._answers = iter(self.answers)

    def ask(self, question: str) -> str | None:
        self.said.append(question)
        return next(self._answers)

    def tell(self, message: str) -> None:
        self.said.append(message)


def workspaces_with(*names: str) -> FakeWorkspaces:
    """kitty whose overlay sits in an OS window holding the Workspaces `names`."""
    return FakeWorkspaces({OVERLAY_ID: snapshot(None, *names, active=None)})


class CreateTest(unittest.TestCase):
    def converse(self, workspaces: FakeWorkspaces, *answers: str | None) -> FakePrompt:
        prompt = FakePrompt(answers)
        create(workspaces, prompt, CWD, OVERLAY_ID)
        return prompt

    def test_a_valid_name_opens_the_workspace_in_the_overlays_directory(self) -> None:
        workspaces = workspaces_with("a")
        prompt = self.converse(workspaces, "  proj-2  ")
        self.assertEqual(workspaces.calls, [("create", "proj-2", CWD)])
        self.assertEqual(prompt.said, [NAME_QUESTION])

    def test_an_invalid_name_is_explained_and_asked_again(self) -> None:
        workspaces = workspaces_with()
        prompt = self.converse(workspaces, "my proj", "my-proj")
        self.assertEqual(workspaces.calls, [("create", "my-proj", CWD)])
        question, problem, again = prompt.said
        self.assertEqual((question, again), (NAME_QUESTION, NAME_QUESTION))
        self.assertIn("'my proj' is not a Workspace name", problem)

    def test_cancelling_or_an_empty_name_creates_nothing(self) -> None:
        for answers in ((None,), ("",), ("   ",), ("bad name", None)):
            with self.subTest(answers=answers):
                workspaces = workspaces_with()
                self.converse(workspaces, *answers)
                self.assertEqual(workspaces.calls, [])

    def test_an_open_name_is_refused_with_an_offer_to_switch_to_it(self) -> None:
        for reply in ("y", " YES "):
            with self.subTest(reply=reply):
                workspaces = workspaces_with("a", "proj")
                prompt = self.converse(workspaces, "proj", reply)
                self.assertEqual(workspaces.calls, [("switch_to", "proj")])
                self.assertIn("Workspace proj is already open. Switch to it?", prompt.said[1])

    def test_declining_the_switch_asks_for_another_name(self) -> None:
        for reply in ("n", ""):
            with self.subTest(reply=reply):
                workspaces = workspaces_with("proj")
                prompt = self.converse(workspaces, "proj", reply, "proj2")
                self.assertEqual(workspaces.calls, [("create", "proj2", CWD)])
                self.assertEqual(prompt.said[-1], NAME_QUESTION)

    def test_cancelling_the_switch_offer_ends_the_conversation(self) -> None:
        workspaces = workspaces_with("proj")
        prompt = self.converse(workspaces, "proj", None)
        self.assertEqual(workspaces.calls, [])
        self.assertEqual(len(prompt.said), 2)


if __name__ == "__main__":
    unittest.main()
