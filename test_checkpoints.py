"""Phase 4.9.8 encrypted checkpoints & explicit resume tests.

Covers crash, lock, restart, cancellation, duplicate prevention, interrupted external effects,
non-resetting step/revision/time budgets, target/mode revalidation, and corruption recovery.
"""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import Mock, patch

import autonomous_agent as aa
import checkpoint_store as cs
import general_reasoner as gr
from memory import MemoryManager
from memory.schemas import TaskStatus
from task_context import Targets


class CheckpointResumeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ckpt_path = self.root / "checkpoints.dpapi"
        self.store = cs.CheckpointStore(self.ckpt_path)
        self.mem = MemoryManager(db_path=self.root / "m.db", facts_path=self.root / "f.dpapi")
        self.addCleanup(self.mem.close)
        self.targets = Targets(memory=self.mem)
        self.cancel = threading.Event()
        self.approve = Mock(return_value=True)
        self.progress = Mock()
        self.notify = Mock()
        self.mode = self.enterContext(patch.object(aa, "get_mode", return_value=aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr, "collect_environment_snapshot", return_value={"execution_mode": "AGENT"}))

    def test_resume_skips_equivalent_interrupted_test_run(self):
        def tests(stack):
            return dict(id=stack, tool="dev_project", args={"action": "run_tests", "stack": stack},
                        label="Run tests", read_only=False)
        independent = dict(id="clock", tool="system_info", args={"kind": "time"}, read_only=True)
        rec = self.store.create(user_text="Run tests and check time", pending_steps=[tests("maven"), independent])
        self.store.save_state(rec.checkpoint_id, in_flight_step=tests("auto"), attempted_count=1)
        pkg = self.store.prepare_resume(rec.checkpoint_id, approve=self.approve)
        self.assertEqual(pkg.remaining_steps, (independent,))

    def test_crash_and_restart_never_replays_completed_or_interrupted_external_write(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}},
                {"id": "s2", "tool": "spotify_play", "args": {"kind": "track", "query": "After Hours"}},
                {"id": "s3", "tool": "system_volume", "args": {"action": "set", "percent": 35}, "independent": True},
            ],
        }, "open chrome, play after hours and set volume to 35")

        # Simulate a hard crash right INSIDE s2 (spotify_play) after s1 completed!
        ran = []
        class _SimulatedCrash(BaseException):
            pass

        def crash_on_s2(step, *args, **kwargs):
            ran.append(step.id)
            if step.id == "s1":
                return True, "Chrome is open."
            if step.id == "s2":
                raise _SimulatedCrash("Power loss mid-external-write")
            return True, "Volume is 35%."

        with patch.object(gr, "execute_step", side_effect=crash_on_s2):
            with self.assertRaises(_SimulatedCrash):
                gr.reason_and_execute(
                    "open chrome, play after hours and set volume to 35",
                    cancel=self.cancel, progress=self.progress, approve=self.approve,
                    notify=self.notify, targets=self.targets, memory=self.mem,
                    plan=plan, checkpoint_store=self.store, expected_targets={"project": "GWEN"},
                )

        # Verify encrypted on disk (zero plaintext!)
        raw_disk = self.ckpt_path.read_bytes()
        self.assertNotIn(b"After Hours", raw_disk)
        self.assertNotIn(b"spotify_play", raw_disk)

        # Simulate full process restart -> load fresh CheckpointStore from disk
        restarted_store = cs.CheckpointStore(self.ckpt_path)
        resumable = restarted_store.list_resumable()
        self.assertEqual(len(resumable), 1)
        ckpt_id = resumable[0].checkpoint_id
        self.assertIsNotNone(resumable[0].in_flight_step)
        self.assertEqual(resumable[0].in_flight_step["id"], "s2")

        # Explicit resume after restart: s1 (completed) and s2 (interrupted write) MUST NOT replay! Only s3 runs!
        ran_after = []
        def run_resumed(step, *args, **kwargs):
            ran_after.append(step.id)
            return True, "Volume is 35%."

        with patch.object(gr, "execute_step", side_effect=run_resumed):
            out = gr.resume_checkpoint(
                ckpt_id, checkpoint_store=restarted_store, cancel=self.cancel,
                progress=self.progress, approve=self.approve, notify=self.notify,
                targets=self.targets, memory=self.mem, current_targets={"project": "GWEN"},
            )
        self.assertEqual(ran_after, ["s3"])
        self.assertEqual(out.status, TaskStatus.PARTIAL)  # honest partial because s2 was interrupted!
        self.assertIn("Skipped interrupted unverified write", out.reply)
        self.assertIn("35%", out.reply)

    def test_lock_and_cancellation_require_explicit_approval_and_prevent_duplicates(self):
        plan = gr.validate_plan({
            "mode": "execute",
            "steps": [
                {"id": "s1", "tool": "theme_set", "args": {"mode": "dark"}},
                {"id": "s2", "tool": "system_volume", "args": {"action": "set", "percent": 40}, "independent": True},
            ],
        }, "switch to dark mode and set volume to 40")

        ran = []
        def cancel_after_s1(step, *args, **kwargs):
            ran.append(step.id)
            if step.id == "s1":
                self.cancel.set()  # Simulate cancellation / workstation lock right after s1 finishes!
                return True, "Windows is in dark mode."
            return True, "Volume is 40%."

        with patch.object(gr, "execute_step", side_effect=cancel_after_s1):
            out1 = gr.reason_and_execute(
                "switch to dark mode and set volume to 40",
                cancel=self.cancel, progress=self.progress, approve=self.approve,
                notify=self.notify, targets=self.targets, memory=self.mem,
                plan=plan, checkpoint_store=self.store,
            )
        self.assertEqual(ran, ["s1"])
        ckpt_id = self.store.list_resumable()[0].checkpoint_id
        self.store.mark_interrupted(ckpt_id, reason="lock")

        # User denies explicit resume -> ZERO steps execute!
        self.cancel.clear()
        deny = Mock(return_value=False)
        with patch.object(gr, "execute_step", side_effect=AssertionError("Must not execute when denied")):
            denied_out = gr.resume_checkpoint(
                ckpt_id, checkpoint_store=self.store, cancel=self.cancel,
                progress=self.progress, approve=deny, notify=self.notify,
            )
        self.assertEqual(denied_out.status, TaskStatus.FAILED)
        self.assertIn("cancelled", denied_out.reply.lower())

        # User approves explicit resume -> s1 is NOT duplicated, only s2 runs!
        ran2 = []
        with patch.object(gr, "execute_step", side_effect=lambda s, *a, **k: (ran2.append(s.id) or True, "Volume is 40%.")):
            ok_out = gr.resume_checkpoint(
                ckpt_id, checkpoint_store=self.store, cancel=self.cancel,
                progress=self.progress, approve=self.approve, notify=self.notify,
            )
        self.assertEqual(ran2, ["s2"])
        self.assertIn("40%", ok_out.reply)

    def test_checkpoints_never_reset_step_revision_or_time_budgets(self):
        ckpt = self.store.create(
            user_text="open chrome and set volume to 50",
            pending_steps=[
                {"id": "s1", "tool": "desktop_app", "args": {"action": "open", "app": "chrome"}, "label": "Open chrome"},
                {"id": "s2", "tool": "system_volume", "args": {"action": "set", "percent": 50}, "label": "Set volume 50%"},
            ],
            max_steps=8, max_revisions=2, max_seconds=120.0,
        )
        # 7 of 8 steps already used -> 2 remaining steps exceed remaining budget (1/8) -> MUST reject!
        self.store.save_state(ckpt.checkpoint_id, attempted_count=7, status="paused")
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(ckpt.checkpoint_id, approve=self.approve)

        # 8 of 8 steps used -> exhausted -> MUST reject!
        self.store.save_state(ckpt.checkpoint_id, attempted_count=8, status="paused")
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(ckpt.checkpoint_id, approve=self.approve)

        # Elapsed time exhausted -> MUST reject!
        self.store.save_state(ckpt.checkpoint_id, attempted_count=1, elapsed_seconds=125.0, status="paused")
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(ckpt.checkpoint_id, approve=self.approve)

    def test_target_drift_observe_mode_version_change_and_corruption_fail_closed(self):
        ckpt = self.store.create(
            user_text="open intellij",
            pending_steps=[{"id": "s1", "tool": "dev_project", "args": {"action": "open_intellij"}, "label": "Open IntelliJ"}],
            expected_targets={"project": "SeatBooking"},
        )
        # Changed target -> rejected
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(ckpt.checkpoint_id, approve=self.approve, current_targets={"project": "Other"})
        # Adapter version changed -> rejected
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(
                ckpt.checkpoint_id, approve=self.approve,
                current_targets={"project": "SeatBooking"},
                current_adapter_versions={"dev_project": "9.9.9"},
            )
        # OBSERVE mode blocks mutating resume
        self.mode.return_value = aa.AgentMode.OBSERVE
        with self.assertRaises(cs.CheckpointError):
            self.store.prepare_resume(ckpt.checkpoint_id, approve=self.approve, current_targets={"project": "SeatBooking"})
        self.mode.return_value = aa.AgentMode.AGENT

        # Corrupted checkpoint file recovers cleanly without crashing
        self.ckpt_path.write_bytes(b"corrupted-not-dpapi-bytes")
        recovered = cs.CheckpointStore(self.ckpt_path)
        self.assertEqual(recovered.list_resumable(), [])


if __name__ == "__main__":
    unittest.main()
