"""All desktop, provider and browser effects are fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, patch
import json

import agent_protocol
import browser_control
import checkpoint_store
import command_router
import execution_context
import general_reasoner as gr
import guided_inspection as guide
import skill_store
from memory.schemas import TaskStatus
from task_context import Targets


class Upgrade(TestCase):
    def setUp(self):
        self.stop = Event()
        self.kw = dict(cancel=self.stop,progress=Mock(),approve=Mock(return_value=True),notify=Mock())
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(gr.aa,"get_mode",return_value=gr.aa.AgentMode.AGENT))
        self.enterContext(patch.object(gr.tool_bridge,"registry",return_value=None))
        self.enterContext(patch.object(gr,"collect_environment_snapshot",return_value={}))
        self.enterContext(patch.object(gr,"record_last_verified_trace"))
        self.action = self.enterContext(patch.object(gr,"execute_step",side_effect=AssertionError))
        self.cloud = self.enterContext(patch.object(gr,"_call_cloud_json",side_effect=AssertionError))

    def test_midcourse_veto(self):
        steps = (gr.TypedAction("s1","system_volume",{"action":"get"},"read",read_only=True),
                 gr.TypedAction("s2","timer_start",{"seconds":30},"timer",depends_on=("s1",)))
        plan = gr.ReasonedPlan("execute",steps=steps,interactive=True)
        for result in ({"proceed":False},{"proceed":True,"steps":[]},{"proceed":1}):
            self.action.reset_mock()
            self.action.side_effect = [gr.StepEvidence(True,"PRIVATE",readback={"percent":60})]
            self.cloud.side_effect = [result]
            out = gr.reason_and_execute("check volume then set a timer",plan=plan,**self.kw)
            self.assertEqual(out.status,TaskStatus.PARTIAL)
            self.action.assert_called_once()
            payload = self.cloud.call_args.args[1]
            self.assertNotIn("PRIVATE",payload)
            self.assertEqual(json.loads(payload)["observed"][0]["percent"],60)

    def test_contradiction_blocks_dependents(self):
        a = gr.control_plan("system_volume",{"action":"set","percent":30}).steps[0]
        b = gr.TypedAction("s2","timer_start",{"seconds":30},"timer",depends_on=("s1",))
        self.action.side_effect = [gr.StepEvidence(True,"OK",readback={"percent":75})]
        out = gr.reason_and_execute("test",plan=gr.ReasonedPlan("execute",steps=(a,b)),local_plan=True,**self.kw)
        self.assertFalse(out.verified)
        self.action.assert_called_once()
        self.cloud.assert_not_called()

    def test_control_discovery_and_drift(self):
        w = (3,"Editor","editor")
        obs = dict(ok=True,hwnd=3,pid=7,controls=[dict(role="Button",label="Find",enabled=True)]*2+
                   [dict(role="Edit",label="PRIVATE",enabled=True),dict(role="Button",label="Disabled",enabled=False)])
        with (patch.object(guide.vision,"select_window",return_value=w),
              patch.object(guide.vision,"_pid_for_hwnd",return_value=7) as pid,
              patch.object(guide.vision,"_window_bounds",return_value=(0,0,100,100)),
              patch.object(guide.windows_agent,"inspect_window",return_value=obs)):
            ok, reply = guide.controls("controls","editor",self.stop)
            self.assertTrue(ok)
            self.assertIn("2 matches",reply)
            self.assertNotIn("PRIVATE",reply)
            self.assertNotIn("Disabled",reply)
            pid.side_effect = [7,9]
            self.assertFalse(guide.controls("controls","editor",self.stop)[0])

    def test_tab_compare(self):
        tabs = [dict(id=i,windowId=8,title=n,url=f"https://example.org/{i}") for i,n in enumerate(("Alpha","Beta"),1)]
        def call(name,args=None):
            if name == "tabs":
                return tabs
            self.assertEqual((name,args["fn"]),("run","read"))
            return dict(text=f"Battery lasts {args['tabId']} hours. Other topic.")
        bridge=Mock()
        bridge.call.side_effect=call
        kind, args=guide.request("compare chrome tabs Alpha and Beta about battery")
        self.assertEqual(kind,"compare_tabs")
        self.assertEqual(args,(["Alpha","Beta"],"battery"))
        ok, reply = guide.compare(bridge,*args,self.stop)
        self.assertTrue(ok,reply)
        self.assertNotIn("Other topic",reply)
        self.assertIn("2 hours",reply)
        tabs[1]["incognito"]=True
        bridge.call.reset_mock()
        with self.assertRaises(browser_control.BrowserError):
            guide.compare(bridge,*args,self.stop)
        bridge.call.assert_called_once_with("tabs")

    def test_skill_feedback(self):
        store = skill_store.SkillStore(self.root/"skills.dpapi")
        for name in ("study notes","study timer"):
            record = store.learn_from_verified_trace(name=name,description="timer",trace_verified=True,
                    trace_steps=[dict(id="s1",tool="timer_start",args={"seconds":60},verified=True)])
            store.record_result(record.skill_id,"completed" if name=="study timer" else "partial")
        fresh = skill_store.SkillStore(store.path)
        self.assertEqual(fresh.suggestions("study")[0].name,"study timer")
        self.assertNotIn(b"study timer",store.path.read_bytes())
        self.assertEqual(command_router.classify("suggest skills for study", Targets()).payload,("suggest","study"))

    def test_resume_checks_after_approval(self):
        for tool,args,key in (("dev_project",{"action":"inspect"},"project_root"),
                              ("chrome_read_page",{},"active_tab")):
            store=checkpoint_store.CheckpointStore(self.root/"c.dpapi")
            rec=store.create(user_text="check",expected_targets={key:"original"},
                             pending_steps=[dict(id="s1",tool=tool,args=args,label="read",read_only=True)])
            with patch.object(execution_context,"identities",side_effect=[{key:"original"},{key:"changed"}]):
                out=gr.resume_checkpoint(rec.checkpoint_id,checkpoint_store=store,**self.kw)
            self.assertFalse(out.verified)
            self.assertIn("changed",out.reply)
            self.action.assert_not_called()

    def test_cached_schemas_remain_isolated(self):
        catalog=gr.available_tools()
        agent_protocol._encoded_definitions.cache_clear()
        first=agent_protocol.definitions(catalog)
        first[0]["function"]["name"]="tampered"
        second=agent_protocol.definitions(catalog)
        self.assertNotEqual(first,second)
        self.assertEqual(agent_protocol._encoded_definitions.cache_info().hits,1)
        self.assertEqual(agent_protocol.definitions({}),[])

    def test_research_routes_are_local(self):
        for text,kind in [("show buttons in the active window","inspect_controls"),
                          ("compare tabs alpha vs beta","compare_tabs"),
                          ("press the find button in editor","button")]:
            self.assertEqual(command_router.classify(text,Targets()).kind,kind)

    def test_navigation_rejects_changed_page(self):
        import run_scope
        tab=dict(id=1,windowId=7,url="https://example.org/docs",title="Guide",active=True)
        bridge=Mock(connected=True)
        scope=run_scope.Scope(self.stop,None,gr.aa.RunBudget())
        for drift in (True,False):
            end=dict(tab,url="https://example.org/elsewhere") if drift else tab
            bridge.call.side_effect=[[tab],[tab],{},[tab],[tab],[tab],
                                     dict(text="Battery life is ten hours."),[end]]
            with run_scope.bind(scope):
                if drift:
                    with self.assertRaises(browser_control.BrowserError):
                        guide.navigate(bridge,"Guide","battery",scope)
                else:
                    ok,reply=guide.navigate(bridge,"Guide","battery",scope)
                    self.assertTrue(ok)
                    self.assertIn("ten hours",reply)
        self.assertFalse(any(c.args[0]=="open" for c in bridge.call.call_args_list))

    def test_dependency_confirmation_allows_original_step_only(self):
        self.enterContext(patch.object(gr,"is_available",return_value=True))
        steps = (gr.TypedAction("s1","system_volume",{"action":"get"},"read",read_only=True),
                 gr.TypedAction("s2","timer_start",{"seconds":30},"timer",depends_on=("s1",)))
        self.action.side_effect = [gr.StepEvidence(True,"checked",readback={"percent":25}),
                                   gr.StepEvidence(True,"timer")]
        self.cloud.side_effect = [{"proceed":True},{"status":"done"}]
        out = gr.reason_and_execute("check volume then start timer",
              plan=gr.ReasonedPlan("execute",steps=steps,interactive=True),**self.kw)
        self.assertTrue(out.verified,out.reply)
        self.assertEqual([c.args[0] for c in self.action.call_args_list],list(steps))

    def test_no_resume_with_unreviewed_read(self):
        store=checkpoint_store.CheckpointStore(self.root/"c.dpapi")
        rec=store.create(user_text="check",expected_targets={"pending_dependency_review":"required"},
                         pending_steps=[dict(id="s2",tool="timer_start",args={"seconds":30},label="start")])
        out=gr.resume_checkpoint(rec.checkpoint_id,checkpoint_store=store,**self.kw)
        self.assertFalse(out.verified)
        self.action.assert_not_called()
        self.kw["approve"].assert_not_called()

    def test_project_identity_changes_without_disclosing_path(self):
        import dev_assistant
        with patch.object(dev_assistant,"resolve_project") as resolve:
            resolve.return_value=Mock(root=self.root)
            first=execution_context.identities({"project_root"},None)
            child=self.root/"second"
            child.mkdir()
            resolve.return_value=Mock(root=child)
            second=execution_context.identities({"project_root"},None)
        self.assertNotEqual(first,second)
        self.assertNotIn(str(self.root),str(first))

    def test_memory_pressure(self):
        import planner
        with patch.dict("os.environ",GWEN_PROVIDER="local"), patch("psutil.virtual_memory") as vm:
            for free,seconds in [(600,5),(1200,25),(3072,120)]:
                vm.return_value.available=free*1024**2
                self.assertEqual(planner.idle_seconds(),seconds)

    def test_verified_pattern_prompts_only_once(self):
        from memory import MemoryManager
        mem=MemoryManager(db_path=self.root/"m.db",facts_path=self.root/"facts.dpapi")
        self.addCleanup(mem.close)
        plan=gr.desktop_plan("open paint then open notepad",["open paint","open notepad"])
        self.action.side_effect=None
        self.action.return_value=gr.StepEvidence(True,"Checked.")
        for n in range(1,5):
            out=gr.reason_and_execute("open paint then open notepad",memory=mem,plan=plan,local_plan=True,**self.kw)
            self.assertTrue(out.verified,out.reply)
            self.assertEqual("save that as a skill" in out.reply,n==3)
        mem.clear_session()
        self.assertFalse(mem.workflow_counts)
