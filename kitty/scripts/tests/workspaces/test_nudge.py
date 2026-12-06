"""Nudge channel: the watcher's datagrams reach this kitty's Sidebar, which refreshes once per burst."""

from __future__ import annotations

import os
import select
import unittest

from kitty_workspaces.fakes import FakeClock, unused_kitty_pid
from kitty_workspaces.nudge import Debouncer, NudgeReceiver, send_nudge

UID = os.getuid()


class SendNudgeTest(unittest.TestCase):
    def test_with_no_sidebar_listening_is_silent(self) -> None:
        send_nudge(UID, unused_kitty_pid())

    def test_reaches_only_the_sidebar_of_its_kitty(self) -> None:
        kitty_pid = unused_kitty_pid()
        receiver = NudgeReceiver(UID, kitty_pid)
        other = NudgeReceiver(UID, kitty_pid + 1)
        self.addCleanup(receiver.close)
        self.addCleanup(other.close)

        send_nudge(UID, kitty_pid)

        readable, _, _ = select.select([receiver, other], [], [], 1.0)
        self.assertEqual(readable, [receiver])

    def test_never_blocks_when_the_sidebar_falls_behind(self) -> None:
        kitty_pid = unused_kitty_pid()
        receiver = NudgeReceiver(UID, kitty_pid)
        self.addCleanup(receiver.close)

        # Far more than a unix datagram queue holds (net.unix.max_dgram_qlen, 512 by default).
        for _ in range(5000):
            send_nudge(UID, kitty_pid)

        self.assertGreater(receiver.drain(), 0)


class NudgeReceiverTest(unittest.TestCase):
    def setUp(self) -> None:
        self.kitty_pid = unused_kitty_pid()
        self.receiver = NudgeReceiver(UID, self.kitty_pid)
        self.addCleanup(self.receiver.close)

    def test_drain_reads_a_whole_burst(self) -> None:
        for _ in range(3):
            send_nudge(UID, self.kitty_pid)

        self.assertEqual(self.receiver.drain(), 3)
        self.assertEqual(self.receiver.drain(), 0)

    def test_drain_without_nudges_does_not_block(self) -> None:
        self.assertEqual(self.receiver.drain(), 0)

    def test_a_second_sidebar_for_the_same_kitty_cannot_listen(self) -> None:
        with self.assertRaises(OSError):
            NudgeReceiver(UID, self.kitty_pid)


class DebouncerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = FakeClock()
        self.debouncer = Debouncer(quiet_s=0.05, max_wait_s=0.1, clock=self.clock)

    def advance(self, seconds: float) -> None:
        self.clock.now += seconds

    def refreshes_after(self, nudge_gaps: list[float]) -> int:
        """Nudge after each gap, checking for a finished burst every 10 ms as a poll loop would; count refreshes."""
        refreshes = 0
        for gap in nudge_gaps:
            for _ in range(round(gap / 0.01)):
                self.advance(0.01)
                refreshes += self.debouncer.burst_over()
            self.debouncer.nudged()
        for _ in range(10):
            self.advance(0.01)
            refreshes += self.debouncer.burst_over()
        return refreshes

    def test_a_burst_gives_one_refresh(self) -> None:
        self.assertEqual(self.refreshes_after([0.0, 0.01, 0.0, 0.02, 0.01]), 1)

    def test_spaced_nudges_each_give_a_refresh(self) -> None:
        self.assertEqual(self.refreshes_after([0.0, 0.1, 0.1]), 3)

    def test_nothing_pending_means_no_refresh_and_no_timeout(self) -> None:
        self.assertFalse(self.debouncer.burst_over())
        self.assertIsNone(self.debouncer.wait_s())

    def test_wait_counts_down_from_the_last_nudge(self) -> None:
        self.debouncer.nudged()
        self.advance(0.02)
        self.debouncer.nudged()
        self.advance(0.03)
        self.assertAlmostEqual(self.debouncer.wait_s() or 0.0, 0.02)
        self.advance(0.1)
        self.assertEqual(self.debouncer.wait_s(), 0.0)

    def test_a_steady_stream_of_nudges_still_refreshes_by_the_max_wait(self) -> None:
        # A nudge every 30 ms for 0.3 s never leaves the 50 ms quiet time: the 0.1 s cap ends the bursts
        # starting at 0.03 s and 0.15 s; the third, from 0.27 s, ends quietly after the last nudge.
        self.assertEqual(self.refreshes_after([0.03] * 10), 3)

    def test_wait_never_runs_past_the_max_wait(self) -> None:
        for _ in range(4):
            self.debouncer.nudged()
            self.advance(0.03)
        self.assertEqual(self.debouncer.wait_s(), 0.0)
        self.assertTrue(self.debouncer.burst_over())


if __name__ == "__main__":
    unittest.main()
