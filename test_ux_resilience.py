"""Tests for Phase 4.9.7/4.9.8 live UX wiring, Spotify wake-up/relinking, 429 resilience, and fast local follow-ups."""
from __future__ import annotations

from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

import autonomous_agent as aa
import checkpoint_store as cp_mod
import command_router
import general_reasoner as gr
import integrations
import llm_resilience
import semantic_intent
import skill_store as sk_mod
from memory import MemoryManager
from memory.schemas import TaskStatus
from safety_guard import RequiredReview


class _DummyTargets:
    def __init__(self, memory=None):
        self.memory = memory
        self.events = []

    def resolve(self, text):
        return text

    def observed(self, *args, **kwargs):
        self.events.append((args, kwargs))


class SkillAndCheckpointRouterUXTests(unittest.TestCase):
    def setUp(self):
        gr.clear_last_verified_trace()
        self._orig_mode = aa.get_mode()
        aa.set_mode(aa.AgentMode.AGENT)

    def tearDown(self):
        gr.clear_last_verified_trace()
        aa.set_mode(self._orig_mode)

    def test_save_list_run_delete_skill_via_router(self):
        with tempfile.TemporaryDirectory() as td:
            sk_path = Path(td) / "skills.dpapi"
            cp_path = Path(td) / "checkpoints.dpapi"
            targets = _DummyTargets()
            gr.record_last_verified_trace(
                "set spotify volume to 30%",
                [gr.TypedAction("s1", "app_volume", {"app": "spotify", "action": "set", "percent": 30}, "Set Spotify volume to 30%")],
            )
            executed = []

            def fake_exec(step, box, cancel, approve, notify, progress, targets=None):
                executed.append((step.tool, dict(step.args)))
                return True, "Spotify volume is 30%."

            with patch.object(sk_mod, "DEFAULT_SKILLS_PATH", sk_path), \
                 patch.object(cp_mod, "DEFAULT_CHECKPOINTS_PATH", cp_path), \
                 patch.object(gr, "execute_step", side_effect=fake_exec):
                # 1. Save skill
                r_save = command_router.classify("save that as a skill called coding mode", targets)
                self.assertEqual(r_save.kind, "skill")
                reply_s, _ = command_router.execute_async(
                    r_save, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None, approve=lambda _: True, notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertIn("coding mode", reply_s.lower())

                # 2. List skills (even allowed in OBSERVE mode!)
                aa.set_mode(aa.AgentMode.OBSERVE)
                r_list = command_router.classify("list my skills", targets)
                self.assertEqual(r_list.kind, "skill")
                self.assertTrue(command_router.allowed(r_list))
                reply_l, _ = command_router.execute_async(
                    r_list, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None, approve=lambda _: True, notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertIn("coding mode", reply_l.lower())

                # Running a skill in OBSERVE mode is blocked at classify()
                r_run_obs = command_router.classify("run my coding mode skill", targets)
                self.assertEqual(r_run_obs.kind, "clarify")

                # 3. Run skill in AGENT mode
                aa.set_mode(aa.AgentMode.AGENT)
                r_run = command_router.classify("run my coding mode skill", targets)
                self.assertEqual(r_run.kind, "skill")
                reply_r, _ = command_router.execute_async(
                    r_run, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None, approve=lambda _: True, notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertIn("30%", reply_r)
                self.assertEqual(executed, [("app_volume", {"app": "spotify", "action": "set", "percent": 30})])

                # 4. Delete skill
                r_del = command_router.classify("delete skill coding mode", targets)
                reply_d, _ = command_router.execute_async(
                    r_del, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None, approve=lambda _: True, notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertIn("deleted skill", reply_d.lower())

    def test_resume_and_discard_interrupted_checkpoint_via_router(self):
        with tempfile.TemporaryDirectory() as td:
            cp_path = Path(td) / "checkpoints.dpapi"
            store = cp_mod.CheckpointStore(path=cp_path)
            s1 = gr.TypedAction("s1", "system_volume", {"action": "set", "percent": 28}, "Set volume to 28%")
            rec = store.create(user_text="set system volume to 28%", pending_steps=[gr._serialize_step(s1)])
            store.save_state(rec.checkpoint_id, status="cancelled", pause_reason="cancellation")

            targets = _DummyTargets()
            approvals = []
            executed = []

            def fake_exec(step, box, cancel, approve, notify, progress, targets=None):
                executed.append(step.tool)
                return True, "Volume is 28%."

            with patch.object(cp_mod, "DEFAULT_CHECKPOINTS_PATH", cp_path), \
                 patch.object(gr, "execute_step", side_effect=fake_exec):
                # Denied resume MUST pass RequiredReview and execute zero writes
                r_res = command_router.classify("resume interrupted task", targets)
                self.assertEqual(r_res.kind, "checkpoint")
                reply_deny, _ = command_router.execute_async(
                    r_res, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None,
                    approve=lambda steps: (approvals.append(steps), False)[1],
                    notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertTrue(any(isinstance(a, RequiredReview) and a.reason == "resume_checkpoint" for a in approvals))
                self.assertEqual(executed, [])
                self.assertIn("cancelled", reply_deny.lower())

                # Approved resume executes remaining step cleanly
                reply_ok, _ = command_router.execute_async(
                    r_res, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None,
                    approve=lambda steps: True,
                    notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertEqual(executed, ["system_volume"])
                self.assertIn("28%", reply_ok)

                # Discard checkpoint route works cleanly
                rec2 = store.create(user_text="temp task", pending_steps=[gr._serialize_step(s1)])
                store.save_state(rec2.checkpoint_id, status="paused")
                r_disc = command_router.classify("discard interrupted task", targets)
                reply_disc, _ = command_router.execute_async(
                    r_disc, brain=None, targets=targets, cancel=threading.Event(),
                    progress=lambda _: None, approve=lambda _: True, notify=lambda _: None, on_fragment=lambda _: None,
                )
                self.assertIn("cleared 1", reply_disc.lower())
                self.assertEqual(store.list_resumable(), [])


class SpotifyWakeupAndRelinkTests(unittest.TestCase):
    def test_idle_computer_device_wakes_and_relinked_track_verifies(self):
        calls = []

        class FakeSpotify:
            def _guess_kind(self, q):
                return "track"

            def find(self, q, kind):
                return {
                    "uri": "spotify:track:ORIG_REMINDER_URI",
                    "name": "Reminder",
                    "artists": [{"name": "The Weeknd"}],
                }

            def devices(self):
                return [
                    {"id": "dev_phone", "type": "Smartphone", "is_active": False, "is_restricted": False},
                    {"id": "dev_pc", "type": "Computer", "is_active": False, "is_restricted": False},
                ]

            def call(self, method, path, params=None, body=None):
                calls.append((method, path, params, body))
                return {}

            def _player(self, method, path, params=None, body=None):
                calls.append(("fallback_player", method, path, params, body))
                return {}

            def state(self):
                # Regional market relinked URI (different top-level URI, linked_from matches!)
                return {
                    "is_playing": True,
                    "item": {
                        "uri": "spotify:track:RELINKED_IN_URI",
                        "linked_from": {"uri": "spotify:track:ORIG_REMINDER_URI"},
                        "name": "Reminder",
                        "artists": [{"name": "The Weeknd"}],
                    },
                }

        reply = integrations.playback(FakeSpotify(), {"query": "Reminder by The Weeknd", "kind": "track"})
        self.assertEqual(reply, "Playing Reminder on Spotify.")
        # Directly targeted idle Computer device_id
        self.assertEqual(calls[0][0], "PUT")
        self.assertEqual(calls[0][1], "/me/player/play")
        self.assertEqual(calls[0][2], {"device_id": "dev_pc"})

    def test_idle_device_transfer_fallback_when_direct_play_errors(self):
        calls = []

        class TransferSpotify:
            def _guess_kind(self, q):
                return "track"

            def find(self, q, kind):
                return {"uri": "spotify:track:REM1", "name": "Reminder", "artists": [{"name": "The Weeknd"}]}

            def devices(self):
                return [{"id": "dev_pc", "type": "Computer", "is_active": False, "is_restricted": False}]

            def call(self, method, path, params=None, body=None):
                calls.append((method, path, params, body))
                if len(calls) == 1:
                    raise RuntimeError("404 NO_ACTIVE_DEVICE")
                return {}

            def state(self):
                return {
                    "is_playing": True,
                    "item": {"uri": "spotify:track:OTHER_EDITION", "name": "Reminder (Explicit)", "artists": [{"name": "The Weeknd"}]},
                }

        reply = integrations.playback(TransferSpotify(), {"query": "Reminder The Weeknd", "kind": "track"})
        self.assertEqual(reply, "Playing Reminder on Spotify.")
        self.assertEqual(calls[1][1], "/me/player")
        self.assertEqual(calls[1][3], {"device_ids": ["dev_pc"], "play": True})
        self.assertEqual(calls[2][1], "/me/player/play")


class LLMResilienceAndFastFollowupTests(unittest.TestCase):
    def test_post_with_retry_recovers_after_429(self):
        r429 = MagicMock(status_code=429, headers={"Retry-After": "0.5"})
        r200 = MagicMock(status_code=200, headers={})
        with patch("llm_resilience.requests.post", side_effect=[r429, r200]) as m_post, \
             patch("llm_resilience._sleep_cancelable", return_value=False) as m_sleep:
            resp = llm_resilience.post_with_retry(
                "https://api.groq.com/openai/v1/chat/completions",
                json_body={"model": "m", "messages": []},
                headers={"Authorization": "Bearer k"},
                provider_id="groq",
                max_retries=2,
            )
        self.assertIs(resp, r200)
        self.assertEqual(m_post.call_count, 2)
        self.assertEqual(m_sleep.call_count, 1)

    def test_429_exhausted_prompts_user_for_openrouter_fallback_without_silent_switch(self):
        seen_reviews = []

        def approve_yes(rev):
            seen_reviews.append(rev)
            return True

        def approve_no(rev):
            seen_reviews.append(rev)
            return False

        with patch("llm_resilience.ai_settings.read", return_value="sk-or-test-key") as m_read:
            # Denied -> returns None (no silent switch!)
            self.assertIsNone(llm_resilience.resolve_approved_fallback("groq", approve=approve_no))
            # Approved -> returns OpenRouter target for this single call
            fb = llm_resilience.resolve_approved_fallback("groq", approve=approve_yes)
            self.assertIsNotNone(fb)
            self.assertEqual(fb[0], "openrouter")
            m_read.assert_called_with("openrouter")
            self.assertTrue(all(isinstance(r, RequiredReview) and r.reason == "provider_fallback" for r in seen_reviews))
            # No approve callback -> never falls back silently
            self.assertIsNone(llm_resilience.resolve_approved_fallback("groq", approve=None))

    def test_fast_local_zero_token_followups_for_system_and_spotify(self):
        with tempfile.TemporaryDirectory() as td:
            mm = MemoryManager(db_path=Path(td) / "memory.db", facts_path=Path(td) / "facts.dpapi")
            try:
                # Cold session: no recent control -> returns None so general_reasoner can inspect live snapshot
                self.assertIsNone(semantic_intent.resolve("mute it", mm))
                self.assertIsNone(semantic_intent.resolve("make it quieter", mm))

                # 1. Verified system volume turn -> fast local system follow-ups!
                t1 = mm.begin_turn("set system volume to 60%", route_kind="tool", provider="direct")
                tk1 = mm.start_task("set system volume to 60%", turn_id=t1.turn_id, route_kind="tool")
                mm.record_action(tk1.task_id, step_id="v1", label="volume", kind="volume", target="", status="completed", verified=True)
                mm.update_task(tk1.task_id, status=TaskStatus.COMPLETED, verified=True)
                mm.complete_turn(t1.turn_id, "Volume is 60%.", route_kind="tool", task_id=tk1.task_id, status="completed")

                targets = _DummyTargets(memory=mm)
                r_mute = command_router.classify("mute it", targets)
                self.assertEqual(r_mute.kind, "tool")
                self.assertEqual(r_mute.payload[1], ("volume", {"action": "mute"}))

                r_louder = command_router.classify("louder", targets)
                self.assertEqual(r_louder.kind, "tool")
                self.assertEqual(r_louder.payload[1], ("volume", {"action": "up"}))

                r_down = command_router.classify("turn it down a bit", targets)
                self.assertEqual(r_down.kind, "tool")
                self.assertEqual(r_down.payload[1], ("volume", {"action": "down"}))

                r_num = command_router.classify("make it 22", targets)
                self.assertEqual(r_num.kind, "agent")
                self.assertEqual(r_num.text, "set system volume to 22%")

                # 2. Verified Spotify volume turn -> fast local Spotify follow-ups!
                t2 = mm.begin_turn("set spotify volume to 50%", route_kind="media", provider="direct")
                tk2 = mm.start_task("set spotify volume to 50%", turn_id=t2.turn_id, route_kind="media")
                mm.record_action(tk2.task_id, step_id="m1", label="spotify vol", kind="media", target="spotify", status="completed", verified=True)
                mm.update_task(tk2.task_id, status=TaskStatus.COMPLETED, verified=True)
                mm.complete_turn(t2.turn_id, "Spotify volume is 50%.", route_kind="media", task_id=tk2.task_id, status="completed")

                r_smute = command_router.classify("actually mute it", targets)
                self.assertEqual(r_smute.kind, "media")
                self.assertEqual(r_smute.payload, ("app_volume", {"app": "spotify", "action": "mute"}))

                r_sdown = command_router.classify("a bit quieter", targets)
                self.assertEqual(r_sdown.kind, "media")
                self.assertEqual(r_sdown.payload, ("app_volume", {"app": "spotify", "action": "down"}))
            finally:
                mm.close()


if __name__ == "__main__":
    unittest.main()
