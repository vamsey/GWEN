"""Phase 4.9.6 standardized capability adapter registry across Windows, Browser, Media, Developer, Memory & Vision.

Every adapter explicitly declares:
  - domain, input_schema, permission_level, effects, readback_strategy,
    cancellation_behavior, reversible, local_only_output, and adapter_version.
All invocations share a common AdapterResult contract with pre/post cancellation
checks and OBSERVE-mode enforcement.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Callable

import autonomous_agent as aa
import browser_control
import dev_assistant
import github_workflow
import integrations
import observation
import planner
import reasoning_agent
import tool_bridge
import tools_gwen
import vision
import web_agent
import windows_agent
import workflows
from app_registry import MIXER_APPS, PLANNER_TARGETS
from jarvis_tools import appvolume, media

ADAPTER_SCHEMA_VERSION = "4.9.6"


@dataclass(frozen=True)
class AdapterSpec:
    name: str
    domain: str  # "windows" | "browser" | "media" | "developer" | "memory" | "vision"
    description: str
    input_schema: dict[str, Any]
    permission_level: str  # "read_only" | "everyday_write" | "approval_required" | "pre_capture_approval"
    effects: tuple[str, ...]
    readback_strategy: str
    cancellation_behavior: str
    reversible: bool = False
    local_only_output: bool = False
    version: str = ADAPTER_SCHEMA_VERSION


@dataclass(frozen=True)
class AdapterResult:
    ok: bool
    verified: bool
    message: str
    adapter: str
    domain: str
    readback: dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False
    reversible_handle: Any = None


def _build_adapters() -> dict[str, AdapterSpec]:
    return {
        # --- Windows domain ---
        "desktop_app": AdapterSpec(
            name="desktop_app",
            domain="windows",
            description="Open, focus, check, or list supported Windows apps.",
            input_schema={"action": ["open", "focus", "check", "list"], "app": list(PLANNER_TARGETS)},
            permission_level="everyday_write",
            effects=("window_launch_or_focus",),
            readback_strategy="win32_ufo_window_verification_with_retry_probe",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=False,
        ),
        "window_action": AdapterSpec(
            name="window_action",
            domain="windows",
            description="Minimize, maximize, or restore a supported Windows app window.",
            input_schema={"action": ["minimize", "maximize", "restore"], "app": list(PLANNER_TARGETS)},
            permission_level="everyday_write",
            effects=("window_geometry_state",),
            readback_strategy="win32_window_placement_readback",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "theme_set": AdapterSpec(
            name="theme_set",
            domain="windows",
            description="Switch Windows system/app theme to dark or light mode.",
            input_schema={"mode": ["dark", "light"]},
            permission_level="everyday_write",
            effects=("windows_theme_registry",),
            readback_strategy="registry_theme_readback",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "timer_start": AdapterSpec(
            name="timer_start",
            domain="windows",
            description="Start a local countdown timer (1..86400s).",
            input_schema={"seconds": {"type": "int", "min": 1, "max": 86400}},
            permission_level="everyday_write",
            effects=("local_timer_thread",),
            readback_strategy="builtin_timer_thread_alive_check",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "timer_list": AdapterSpec(
            name="timer_list",
            domain="windows",
            description="List active local timers.",
            input_schema={},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="local_timer_table_read",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "system_info": AdapterSpec(
            name="system_info",
            domain="windows",
            description="Read local time, date, system status, or CPU/RAM stats.",
            input_schema={"kind": ["time", "date", "status", "stats"]},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="direct_os_metric_read",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        # --- Media & Audio domain ---
        "system_volume": AdapterSpec(
            name="system_volume",
            domain="media",
            description="Set (0..100), get, adjust up/down (5..35), mute, or unmute Windows master volume.",
            input_schema={"action": ["set", "get", "up", "down", "mute", "unmute"], "percent": {"type": "int", "min": 0, "max": 100}},
            permission_level="everyday_write",
            effects=("windows_master_audio",),
            readback_strategy="pycaw_endpoint_scalar_and_mute_readback",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "app_volume": AdapterSpec(
            name="app_volume",
            domain="media",
            description="Set, get, adjust up/down, mute, or unmute an allowlisted app's Windows mixer volume.",
            input_schema={"app": list(MIXER_APPS), "action": ["set", "get", "up", "down", "mute", "unmute"], "percent": {"type": "int", "min": 0, "max": 100}},
            permission_level="everyday_write",
            effects=("windows_app_audio_mixer",),
            readback_strategy="pycaw_all_matching_sessions_poll",
            cancellation_behavior="cooperative_polling_cancel",
            reversible=True,
        ),
        "media_control": AdapterSpec(
            name="media_control",
            domain="media",
            description="Control active Windows media transport (play/pause/next/previous/stop).",
            input_schema={"action": ["play", "pause", "play_pause", "next", "previous", "stop"], "app": "optional"},
            permission_level="everyday_write",
            effects=("winrt_media_transport",),
            readback_strategy="winrt_session_playback_status_poll",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        "spotify_play": AdapterSpec(
            name="spotify_play",
            domain="media",
            description="Play a track, artist, playlist, or liked songs on Spotify.",
            input_schema={"kind": ["track", "artist", "playlist", "liked"], "query": {"type": "str", "max_len": 120}},
            permission_level="everyday_write",
            effects=("spotify_playback_state",),
            readback_strategy="spotify_me_player_uri_verification",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=False,
        ),
        "spotify_playlists": AdapterSpec(
            name="spotify_playlists",
            domain="media",
            description="List the user's Spotify playlists.",
            input_schema={},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="spotify_api_list_read",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
        ),
        # --- Browser domain ---
        "chrome_youtube_tab": AdapterSpec(
            name="chrome_youtube_tab",
            domain="browser",
            description="Activate YouTube tab in Chrome, optionally opening youtube.com on confirmed absence.",
            input_schema={"open_if_missing": {"type": "bool"}},
            permission_level="everyday_write",
            effects=("chrome_tab_activation_or_open",),
            readback_strategy="chrome_tab_binding_host_and_active_revalidation",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=False,
            local_only_output=True,
        ),
        "chrome_tab": AdapterSpec(
            name="chrome_tab",
            domain="browser",
            description="Activate an existing Chrome tab matching name.",
            input_schema={"name": {"type": "str", "max_len": 64}},
            permission_level="everyday_write",
            effects=("chrome_tab_activation",),
            readback_strategy="chrome_tab_active_revalidation",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=True,
            local_only_output=True,
        ),
        "chrome_tabs_list": AdapterSpec(
            name="chrome_tabs_list",
            domain="browser",
            description="List open Chrome tabs.",
            input_schema={},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="chrome_bridge_tab_inventory",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
            local_only_output=True,
        ),
        "chrome_video": AdapterSpec(
            name="chrome_video",
            domain="browser",
            description="Control an existing Chrome/YouTube video (negative-guarded: never opens a new tab).",
            input_schema={"action": ["play", "pause", "mute", "unmute"], "youtube": {"type": "bool"}},
            permission_level="everyday_write",
            effects=("chrome_dom_media_element",),
            readback_strategy="chrome_tab_binding_and_media_state_poll",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=True,
            local_only_output=True,
        ),
        "youtube_search_play": AdapterSpec(
            name="youtube_search_play",
            domain="browser",
            description="Search YouTube in Chrome and play the first matching video (zero-vision).",
            input_schema={"query": {"type": "str", "max_len": 120}},
            permission_level="everyday_write",
            effects=("chrome_navigation_and_playback",),
            readback_strategy="chrome_dom_video_paused_false_readback",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=False,
            local_only_output=True,
        ),
        "chrome_read_page": AdapterSpec(
            name="chrome_read_page",
            domain="browser",
            description="Extract and summarize the active non-sensitive Chrome tab locally.",
            input_schema={},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="chrome_tab_binding_pre_and_post_stability_check",
            cancellation_behavior="cooperative_pre_and_post_check",
            reversible=True,
            local_only_output=True,
        ),
        "web_agent_browse": AdapterSpec(
            name="web_agent_browse",
            domain="browser",
            description="Run an isolated, approval-gated, DOM-first multi-step web agent (zero screenshots, clean profile).",
            input_schema={"goal": {"type": "str", "max_len": 600}, "start_url": {"type": "str", "optional": True}},
            permission_level="approval_required",
            effects=("isolated_browser_cdp_session",),
            readback_strategy="cdp_dom_and_value_readback",
            cancellation_behavior="cooperative_pre_and_post_step_check",
            reversible=False,
            local_only_output=True,
        ),
        # --- Developer domain ---
        "dev_project": AdapterSpec(
            name="dev_project",
            domain="developer",
            description="Inspect project, check Git status/branch/diff/log, open IDE, or run allowlisted Maven/Gradle tests.",
            input_schema={
                "action": ["inspect", "open_vscode", "open_intellij", "run_tests", "git_status", "git_branch", "git_diff", "git_log"],
                "stack": ["auto", "maven", "gradle"],
            },
            permission_level="everyday_write",
            effects=("ide_launch_or_allowlisted_build",),
            readback_strategy="process_exit_code_and_redacted_diagnostics_or_git_cli",
            cancellation_behavior="terminate_process_tree",
            reversible=False,
            local_only_output=True,
        ),
        "dev_patch_apply": AdapterSpec(
            name="dev_patch_apply",
            domain="developer",
            description="Preview and apply an approved, reversible, SHA-256-guarded source patch inside the project.",
            input_schema={"relative_path": {"type": "str"}, "old_text": {"type": "str"}, "new_text": {"type": "str"}, "reason": {"type": "str"}},
            permission_level="approval_required",
            effects=("project_source_file_write",),
            readback_strategy="sha256_pre_and_post_image_verification",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
            local_only_output=True,
        ),
        "dev_patch_rollback": AdapterSpec(
            name="dev_patch_rollback",
            domain="developer",
            description="Roll back a previously applied PatchRecord, restoring the exact original file contents.",
            input_schema={"record": "PatchRecord"},
            permission_level="everyday_write",
            effects=("project_source_file_restore",),
            readback_strategy="sha256_original_image_restoration",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
            local_only_output=True,
        ),
        # --- Memory & Vision domains ---
        "recall_memory": AdapterSpec(
            name="recall_memory",
            domain="memory",
            description="Recall or list locally stored user memories.",
            input_schema={"action": ["recall", "list_memories"], "query": {"type": "str", "max_len": 100}},
            permission_level="read_only",
            effects=("none",),
            readback_strategy="dpapi_memory_store_read",
            cancellation_behavior="immediate_pre_dispatch",
            reversible=True,
            local_only_output=True,
        ),
        "screen_vision": AdapterSpec(
            name="screen_vision",
            domain="vision",
            description="Pre-capture-approved read-only window or desktop display vision via Qwen 3.8 27B Vision.",
            input_schema={"scope": ["window", "display"], "target": "optional", "question": {"type": "str", "max_len": 220}},
            permission_level="pre_capture_approval",
            effects=("in_memory_capture_and_vision_api",),
            readback_strategy="window_bounds_topology_and_private_window_revalidation",
            cancellation_behavior="abort_before_capture_and_send",
            reversible=True,
            local_only_output=True,
        ),
    }


ADAPTERS: dict[str, AdapterSpec] = _build_adapters()


def get_adapter(name: str) -> AdapterSpec | None:
    return ADAPTERS.get(name)


def adapter_versions() -> dict[str, str]:
    return {name: spec.version for name, spec in ADAPTERS.items()}


def is_read_only_call(name: str, args: dict[str, Any]) -> bool:
    spec = ADAPTERS.get(name)
    if spec is None:
        return False
    if spec.permission_level == "read_only":
        return True
    if name == "web_agent_browse":
        report = web_agent.run_web_agent(
            str(a.get("goal") or ""),
            start_url=str(a.get("start_url") or ""),
            approve=approve,
            cancel=cancel,
            progress=progress,
            max_steps=int(a.get("max_steps", web_agent.DEFAULT_MAX_STEPS)),
            headless=bool(a.get("headless", True)),
        )
        return _done(
            report.verified,
            report.format_reply(),
            readback={
                "status": report.status,
                "steps_executed": report.steps_executed,
                "visited_urls": list(report.visited_urls),
                "screenshots_taken": report.screenshots_taken,
            },
        )

    if name == "screen_vision":
        return True
    if name == "desktop_app" and args.get("action") in {"check", "list"}:
        return True
    if name in {"system_volume", "app_volume"} and args.get("action") == "get":
        return True
    if name == "dev_project" and args.get("action") in {"inspect", "git_status", "git_branch", "git_diff", "git_log"}:
        return True
    return False


def invoke(
    name: str,
    args: dict[str, Any],
    *,
    label: str = "",
    box=None,
    cancel=None,
    approve: Callable[[list[str]], bool] | None = None,
    notify: Callable[[str], None] | None = None,
    progress: Callable[[str], None] | None = None,
    targets=None,
    project_root=None,
) -> AdapterResult:
    """Execute one standardized capability adapter with cancellation, OBSERVE, and readback checks."""
    spec = ADAPTERS.get(name)
    if spec is None:
        return AdapterResult(False, False, f"Unknown adapter: {name}", name, "unknown")

    approve = approve or (lambda _: False)
    notify = notify or (lambda _: None)
    progress = progress or (lambda _: None)

    if cancel is not None and cancel.is_set():
        return AdapterResult(False, False, "Stopped.", name, spec.domain, cancelled=True)

    ro = is_read_only_call(name, args)
    if aa.get_mode() == aa.AgentMode.OBSERVE and not ro:
        return AdapterResult(
            False, False,
            "Observe mode allows inspection only. Switch to Assist or Agent to run commands.",
            name, spec.domain,
        )

    a = args or {}
    step_label = label or name

    def _done(ok: bool, msg: str, *, readback: dict[str, Any] | None = None, handle=None) -> AdapterResult:
        if cancel is not None and cancel.is_set():
            return AdapterResult(False, False, "Stopped.", name, spec.domain, cancelled=True)
        return AdapterResult(
            ok=bool(ok),
            verified=bool(ok),
            message=msg,
            adapter=name,
            domain=spec.domain,
            readback=readback or {},
            cancelled=False,
            reversible_handle=handle,
        )

    # --- Windows adapters ---
    if name == "desktop_app":
        action = a["action"]
        cmd = "list apps" if action == "list" else f"{action} {a['app']}"
        task = planner.COMMANDS[cmd]
        report = windows_agent.execute(task, cancel)
        ok = windows_agent.verified(task, report)
        if not ok and action in {"open", "check"} and cancel is not None and not cancel.wait(0.4):
            check_task = ("check", a["app"])
            probe = windows_agent.execute(check_task, cancel)
            if windows_agent.verified(check_task, probe):
                return _done(True, probe, readback={"probe": "delayed_window_check"})
        return _done(ok, report, readback={"action": action, "app": a.get("app", "")})

    if name == "window_action":
        report = tool_bridge.run("window_action", a, approve, notify, step_label)
        ok = tool_bridge.verified("window_action", a, report)
        return _done(ok, report, readback={"window_action": a["action"], "app": a["app"]})

    if name == "theme_set":
        report = tool_bridge.run("theme", {"mode": a["mode"]}, approve, notify, step_label)
        ok = tool_bridge.verified("theme", {"mode": a["mode"]}, report)
        return _done(ok, report, readback={"mode": a["mode"]})

    if name == "timer_start":
        if not box:
            return _done(False, "Timer tool unavailable.")
        from jarvis.tools import builtin
        box.context["notify"] = notify
        report = box.run("set_timer", {"seconds": a["seconds"]})
        match = re.match(r"Timer (\d+) set", report or "")
        tid = int(match[1]) if match else None
        entry = builtin._timers.get(tid) if tid is not None else None
        ok = bool(entry and entry[0].is_alive())
        return _done(ok, report if ok else "Timer could not be verified.", readback={"timer_id": tid, "seconds": a["seconds"]})

    if name == "timer_list":
        report = tool_bridge.run("list_timers", {}, approve, notify, step_label)
        ok = report == "No active timers." or bool(re.fullmatch(r"#\d+: '.+' in -?\d+s(?:; #\d+: '.+' in -?\d+s)*",report or ""))
        return _done(ok, report, readback={"count": len(re.findall(r"(?:^|; )#\d+:",report))} if ok else {})

    if name == "system_info":
        kind = a["kind"]
        if kind in {"time", "date"}:
            return _done(True, tools_gwen.local(kind), readback={"kind": kind})
        tname = "system_status" if kind == "status" else "system_stats"
        report = tool_bridge.run(tname, {}, approve, notify, step_label)
        ok = bool(report) and "unavailable" not in report.lower()
        return _done(ok, report, readback={"kind": kind})

    # --- Media & Audio adapters ---
    if name in {"system_volume", "app_volume"} and a.get("action") == "set" and cancel is not None:
        # One physical implementation for locally parsed and model-selected absolute controls.
        import agent_tasks
        tool = "volume" if name == "system_volume" else "mixer"
        ok, report = agent_tasks.perform(agent_tasks.Step(tool, a, step_label), box, cancel, approve, notify)
        return _done(ok, report, readback=dict(a) if ok else {})

    if name == "system_volume":
        act = a["action"]
        if act in {"up", "down"}:
            cur_rep = tool_bridge.run("volume", {"action": "get"}, approve, notify, "Check system volume")
            m = re.search(r"(\d{1,3})\s*%", cur_rep or "")
            if not m:
                return _done(False, "Could not read current system volume.")
            cur = int(m[1])
            if cur > 100:
                return _done(False, "Invalid system volume readback.")
            if act == "up" and cur >= 85:
                return _done(False, f"Volume is already {cur}%. The automatic increase limit is 85%.")
            delta = int(a.get("percent", 15))
            target_pct = max(0, cur - delta) if act == "down" else min(85, cur + delta)
            v_args = {"action": "set", "percent": target_pct}
        elif act in {"mute", "unmute"}:
            v_args = {"action": act}
        elif act == "set":
            v_args = {"action": "set", "percent": a["percent"]}
        else:
            v_args = {"action": "get"}
        report = tool_bridge.run("volume", v_args, approve, notify, step_label)
        ok = tool_bridge.verified("volume", v_args, report)
        observed = re.fullmatch(r"Volume is (\d{1,3})%( \(muted\))?\.?", report or "")
        data = {"percent":int(observed[1]), "muted":bool(observed[2])} if ok and observed else {}
        return _done(ok, report, readback=data)

    if name == "app_volume":
        ok, report = appvolume.control(**a)
        # Never upgrade a failed multi-session write using only the first session.
        data = {"app": a["app"], "action": a["action"]}
        observed = re.search(r" is at (\d{1,3})%( \(muted\))?\.?$", report or "")
        if ok and observed:
            data.update(percent=int(observed[1]), muted=bool(observed[2]))
        return _done(ok, report, readback=data)

    if name == "media_control":
        ok, report = media.control(**a)
        return _done(ok, report, readback=dict(a))

    if name == "spotify_play":
        if not box:
            return _done(False, "Spotify integration unavailable.")
        report = integrations.run(("spotify_play", a), box, approve, notify, cancel, progress)
        ok = bool(report) and report.startswith(("Playing ", "Playback is active"))
        return _done(ok, report, readback={"kind": a["kind"], "query": a.get("query", "")})

    if name == "spotify_playlists":
        if not box:
            return _done(False, "Spotify integration unavailable.")
        report = integrations.run(("spotify_playlist", {"action": "list"}), box, approve, notify, cancel, progress)
        ok = bool(report) and not any(x in report.lower() for x in ("isn't linked", "couldn't", "unavailable", "no playlists"))
        return _done(ok, report)

    # --- Browser adapters ---
    if name in {"chrome_youtube_tab", "chrome_tab"}:
        if not box:
            return _done(False, "Chrome integration unavailable.")
        from jarvis import chrome_bridge
        from threading import Event
        bridge = chrome_bridge.get(box.cfg)
        if not bridge or not bridge.connected:
            return _done(False, "Chrome extension isn't connected.")
        stop = cancel if cancel is not None else Event()
        if name == "chrome_youtube_tab" and a.get("open_if_missing", True):
            ok, report = reasoning_agent.ensure_youtube(bridge, stop)
            return _done(ok, report, readback={"open_if_missing": True})
        target = "youtube" if name == "chrome_youtube_tab" else a["name"]
        ok, report = browser_control.focus_existing_tab(bridge, target, stop)
        return _done(ok, report, readback={"name": target} if ok else {})

    if name == "chrome_tabs_list":
        if not box:
            return _done(False, "Chrome integration unavailable.")
        report = integrations.run(("chrome_tabs", {}), box, approve, notify, cancel, progress)
        ok = bool(re.match(r"(?:You have [1-9]\d* tabs? open: |Chrome has no tabs open\.$)", report or ""))
        return _done(ok, report)

    if name == "chrome_video":
        if not box:
            return _done(False, "Chrome integration unavailable.")
        report = integrations.run(("chrome_video", a), box, approve, notify, cancel, progress)
        ok = report in {"Video paused.", "Video playing.", "Video muted.", "Video unmuted."}
        return _done(ok, report, readback=dict(a))

    if name == "youtube_search_play":
        if not box:
            return _done(False, "Chrome integration unavailable.")
        res = browser_control.search_and_play_first_video(a["query"], box, cancel=cancel, progress=progress)
        return _done(bool(res.get("ok")), res.get("message") or res.get("error") or "YouTube search failed.", readback=res)

    if name == "chrome_read_page":
        ok, report = workflows.summarize_tab(cancel, structured=True)
        return _done(ok, report, readback={"local_only": True})

    # --- Developer adapters ---
    if name == "dev_project":
        act = a["action"]
        try:
            project = dev_assistant.resolve_project(path=project_root, box=box)
        except Exception as exc:
            return _done(False, str(exc) or "No saved coding project configured.")
        if act == "inspect":
            msg = (
                f"Project: {project.name} ({project.root})\n"
                f"Build: {project.build_system}"
                + (" (Spring Boot)" if project.is_spring_boot else "")
                + f" | Git: {'yes' if project.is_git_repo else 'no'}"
            )
            return _done(True, msg, readback={"name": project.name, "build_system": project.build_system, "spring_boot": project.is_spring_boot})
        if act in {"open_vscode", "open_intellij"}:
            ide = "intellij" if act == "open_intellij" else "vs code"
            res = dev_assistant.open_workspace(project, ide, approve, cancel)
            ok = bool(res.get("ok"))
            msg = f"Opened {project.name} in {res['ide']}." if ok else res.get("error", "Could not open IDE.")
            return _done(ok, msg, readback=res)
        if act == "run_tests":
            stack = a.get("stack", "auto")
            if stack != "auto" and project.build_system != stack:
                return _done(False, f"Project '{project.name}' uses {project.build_system}, not {stack}.")
            try:
                res = dev_assistant.run_build(project, "test", approve, cancel)
                msg = (
                    f"{project.build_system.title()} tests {'PASSED' if res.ok else 'FAILED'} in {res.duration_s:.1f}s.\n"
                    f"{res.diagnostics.root_cause_explanation}"
                )
                from memory.project import project_id_for_path
                return _done(bool(res.ok), msg, readback={"exit_code": res.exit_code,
                    "duration_s": res.duration_s, "project_id": project_id_for_path(project.root)})
            except dev_assistant.DevError as exc:
                return _done(False, str(exc))
        try:
            if act == "git_diff":
                d = github_workflow.diff_summary(project.root)
                return _done(True, dev_assistant.redact_sensitive(d or "No unstaged diff."))
            st = github_workflow.inspect_repo(project.root)
            if act == "git_branch":
                return _done(True, f"Branch: {st.branch} (HEAD {st.head_sha[:10]}, upstream: {st.upstream or 'none'}, +{st.ahead}/-{st.behind})", readback={"branch": st.branch, "head": st.head_sha})
            if act == "git_log":
                return _done(True, dev_assistant.redact_sensitive("\n".join(st.recent_commits) or "No commits yet."))
            return _done(
                True,
                f"Repo: {st.root.name} | Branch: {st.branch} ({st.head_sha[:10]})\n"
                f"Remote: {st.remote_url or 'none'} | Staged: {len(st.staged)} | Modified: {len(st.modified)} | Untracked: {len(st.untracked)}",
                readback={"branch": st.branch, "staged": len(st.staged), "modified": len(st.modified)},
            )
        except github_workflow.GitWorkflowError as exc:
            return _done(False, str(exc))

    if name == "dev_patch_apply":
        try:
            project = dev_assistant.resolve_project(path=project_root, box=box)
            patch_obj = dev_assistant.FilePatch(
                relative_path=str(a["relative_path"]),
                old_text=str(a["old_text"]),
                new_text=str(a["new_text"]),
                reason=str(a.get("reason", "Apply reviewed patch")),
            )
            record = dev_assistant.apply_patch(project, patch_obj, approve, cancel)
            return _done(
                True,
                f"Applied patch to {record.relative_path} (reversible).",
                readback={"relative_path": record.relative_path, "before_sha": record.original_sha256, "after_sha": record.patched_sha256},
                handle=record,
            )
        except Exception as exc:
            return _done(False, str(exc))

    if name == "dev_patch_rollback":
        try:
            project = dev_assistant.resolve_project(path=project_root, box=box)
            record = a["record"]
            res = dev_assistant.rollback_patch(project, record)
            ok = bool(res.get("ok"))
            return _done(ok, res.get("message") or res.get("error") or ("Rolled back patch." if ok else "Rollback failed."), readback=res)
        except Exception as exc:
            return _done(False, str(exc))

    # --- Memory & Vision adapters ---
    if name == "recall_memory":
        if not box:
            return _done(False, "Memory store unavailable.")
        task_tuple = (
            ("list_memories", {}) if a["action"] == "list_memories"
            else ("recall", {"words": re.findall(r"\w+", a["query"].lower())})
        )
        report = integrations.run(task_tuple, box, approve, notify, cancel, progress)
        ok = bool(report) and not report.startswith(("No matching", "Memory unavailable"))
        return _done(ok, report)

    if name == "web_agent_browse":
        report = web_agent.run_web_agent(
            str(a.get("goal") or ""),
            start_url=str(a.get("start_url") or ""),
            approve=approve,
            cancel=cancel,
            progress=progress,
            max_steps=int(a.get("max_steps", web_agent.DEFAULT_MAX_STEPS)),
            headless=bool(a.get("headless", True)),
        )
        return _done(
            report.verified,
            report.format_reply(),
            readback={
                "status": report.status,
                "steps_executed": report.steps_executed,
                "visited_urls": list(report.visited_urls),
                "screenshots_taken": report.screenshots_taken,
            },
        )

    if name == "screen_vision":
        if a["scope"] == "display":
            report = vision.run_display(None, a["question"], approve, cancel, progress, require_opt_in=False)
        else:
            cache = getattr(targets, "observations", None)
            report = vision.inspect_structured_first(
                {"target": a.get("target"), "question": a["question"]},
                approve,
                cancel,
                progress,
                cache=cache,
                require_opt_in=False,
            )
        low_v = (report or "").lower()
        ok_vis = bool(report) and not any(
            m in low_v for m in (
                "cancelled", "stopped", "revoked", "couldn't", "failed", "not found",
                "enable screen vision", "full-display vision is off", "blocked",
                "no matching", "no description", "expired", "unavailable", "needs an api key",
            )
        )
        return _done(ok_vis, report, readback={"scope": a["scope"]})

    return _done(False, f"Unsupported adapter: {name}")
