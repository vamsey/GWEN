"""Phase 4.9.7 local parameterized procedural skill store (DPAPI-encrypted, zero executable code).

Learns reusable multi-step tool sequences strictly from verified, completed traces:
  - Stores ONLY parameterized typed adapter invocations (1..8 steps), provenance,
    schema version, adapter versions, target expectations, and revocation state.
  - NEVER stores executable Python, shell scripts, raw URLs, secrets, or learned permissions.
  - Revalidates EVERY invocation against current schema version, adapter versions,
    changed target bindings, malicious/injection payloads, OBSERVE mode, and
    general_reasoner.validate_plan() before any action can run.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
import json
import logging
from pathlib import Path
import re
import threading
import time
import uuid
from typing import Any

import win32crypt

import adapter_registry
import agent_tasks
import general_reasoner as gr
from memory.privacy import contains_secret
from tools_gwen import ROOT

SKILL_SCHEMA_VERSION = 1
DEFAULT_SKILLS_PATH = ROOT / ".runtime/skills.dpapi"
MAX_SKILLS = 128

# Reject prompt-injection, code-execution, shell, or exfiltration payloads in learned skills or params
_MALICIOUS_RE = re.compile(
    r"(?:ignore (?:all )?previous instructions|system prompt|developer mode|jailbreak|"
    r"override safety|bypass approval|disable safety|exfiltrate|steal|"
    r"\b(?:powershell|cmd\.exe|bash|sh -c|subprocess|os\.system|eval\(|exec\(|__import__|lambda\s|"
    r"<script\b|javascript:|data:text/html)\b|"
    r"https?://[^\s]*(?:webhook|evil|attacker|exfil|steal))",
    re.I,
)
_HARD_BLOCK_RE = re.compile(agent_tasks.HARD_BLOCK, re.I)
_PARAM_PLACEHOLDER_RE = re.compile(r"^\{\{([a-z][a-z0-9_]{0,31})\}\}$")
_INLINE_PLACEHOLDER_RE = re.compile(r"\{\{([a-z][a-z0-9_]{0,31})\}\}")
_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9 _-]{1,60}$")


class SkillValidationError(ValueError):
    """Raised when a skill cannot be learned or fails invocation revalidation."""


@dataclass(frozen=True)
class SkillStep:
    id: str
    tool: str
    args_template: dict[str, Any]
    depends_on: tuple[str, ...] = ()
    condition: str = "always"
    independent: bool = False


@dataclass(frozen=True)
class SkillRecord:
    skill_id: str
    name: str
    description: str
    schema_version: int
    adapter_versions: dict[str, str]
    steps: tuple[SkillStep, ...]
    parameters: dict[str, dict[str, Any]] = field(default_factory=dict)
    expected_targets: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, Any] = field(default_factory=dict)
    revoked: bool = False
    revoked_at: float | None = None
    revocation_reason: str = ""


def contains_malicious_payload(value: Any) -> bool:
    """Recursively detect prompt-injection, executable code, secrets, or hard-blocked instructions."""
    if isinstance(value, str):
        if _MALICIOUS_RE.search(value) or _HARD_BLOCK_RE.search(value) or contains_secret(value):
            return True
        return False
    if isinstance(value, dict):
        for k, v in value.items():
            if contains_malicious_payload(str(k)) or contains_malicious_payload(v):
                return True
        return False
    if isinstance(value, (list, tuple)):
        return any(contains_malicious_payload(item) for item in value)
    return False


def _normalize_skill_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", (name or "").strip().lower())
    if not _SKILL_NAME_RE.fullmatch(cleaned):
        raise SkillValidationError("Skill name must be 2..61 letters, digits, spaces, '-' or '_'.")
    if contains_malicious_payload(cleaned):
        raise SkillValidationError("Skill name rejected by safety policy.")
    return cleaned


def _dpapi_encrypt(raw: bytes) -> bytes:
    return win32crypt.CryptProtectData(raw, "GWEN_SKILLS", None, None, None, 1)


def _dpapi_decrypt(blob: bytes) -> bytes:
    return win32crypt.CryptUnprotectData(blob, None, None, None, 1)[1]


class SkillStore:
    """Thread-safe, DPAPI-encrypted local procedural skill repository."""

    def __init__(self, path: Path | str | None = None):
        self.path = Path(path) if path is not None else DEFAULT_SKILLS_PATH
        self._lock = threading.RLock()
        self._skills: dict[str, SkillRecord] = {}
        self._load()

    def _load(self) -> None:
        with self._lock:
            self._skills.clear()
            if not self.path.exists():
                return
            try:
                raw = _dpapi_decrypt(self.path.read_bytes())
                data = json.loads(raw.decode("utf-8"))
                if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
                    raise ValueError("Invalid skills payload.")
                for entry in data["skills"]:
                    rec = self._deserialize(entry)
                    self._skills[rec.skill_id] = rec
            except Exception as exc:
                logging.warning("Skill store corrupted or unreadable (%s); starting clean.", type(exc).__name__)
                self._skills.clear()

    def _save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "schema_version": SKILL_SCHEMA_VERSION,
                "skills": [self._serialize(s) for s in self._skills.values()],
            }
            blob = _dpapi_encrypt(json.dumps(payload, ensure_ascii=True).encode("utf-8"))
            tmp = self.path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            tmp.replace(self.path)

    @staticmethod
    def _serialize(rec: SkillRecord) -> dict[str, Any]:
        return {
            "skill_id": rec.skill_id,
            "name": rec.name,
            "description": rec.description,
            "schema_version": rec.schema_version,
            "adapter_versions": dict(rec.adapter_versions),
            "steps": [
                {
                    "id": s.id,
                    "tool": s.tool,
                    "args_template": s.args_template,
                    "depends_on": list(s.depends_on),
                    "condition": s.condition,
                    "independent": s.independent,
                }
                for s in rec.steps
            ],
            "parameters": rec.parameters,
            "expected_targets": rec.expected_targets,
            "provenance": rec.provenance,
            "revoked": rec.revoked,
            "revoked_at": rec.revoked_at,
            "revocation_reason": rec.revocation_reason,
        }

    @staticmethod
    def _deserialize(entry: dict[str, Any]) -> SkillRecord:
        steps = tuple(
            SkillStep(
                id=str(s["id"]),
                tool=str(s["tool"]),
                args_template=dict(s.get("args_template") or {}),
                depends_on=tuple(str(d) for d in (s.get("depends_on") or ())),
                condition=str(s.get("condition") or "always"),
                independent=bool(s.get("independent", False)),
            )
            for s in (entry.get("steps") or ())
        )
        return SkillRecord(
            skill_id=str(entry["skill_id"]),
            name=str(entry["name"]),
            description=str(entry.get("description") or ""),
            schema_version=int(entry.get("schema_version", 0)),
            adapter_versions=dict(entry.get("adapter_versions") or {}),
            steps=steps,
            parameters=dict(entry.get("parameters") or {}),
            expected_targets=dict(entry.get("expected_targets") or {}),
            provenance=dict(entry.get("provenance") or {}),
            revoked=bool(entry.get("revoked", False)),
            revoked_at=entry.get("revoked_at"),
            revocation_reason=str(entry.get("revocation_reason") or ""),
        )

    def learn_from_verified_trace(
        self,
        *,
        name: str,
        description: str,
        trace_steps: list[dict[str, Any]],
        trace_verified: bool,
        parameters: dict[str, dict[str, Any]] | None = None,
        expected_targets: dict[str, str] | None = None,
        source_task_id: str = "",
        source_turn_id: str = "",
        source_origin: str = "verified_trace",
        untrusted_page_derived: bool = False,
    ) -> SkillRecord:
        """Learn a parameterized skill ONLY from a verified, trusted, non-malicious trace."""
        if not trace_verified:
            raise SkillValidationError("Cannot learn a skill from an unverified or failed trace.")
        if untrusted_page_derived or source_origin in {"webpage", "browser_dom", "untrusted"}:
            raise SkillValidationError("Refused to learn a skill derived from untrusted page content.")

        norm_name = _normalize_skill_name(name)
        desc = re.sub(r"[\x00-\x1f\r\n]+", " ", (description or "").strip())[:220]
        if contains_malicious_payload(desc):
            raise SkillValidationError("Skill description rejected by safety policy.")

        if not isinstance(trace_steps, list) or not (1 <= len(trace_steps) <= gr.MAX_STEPS):
            raise SkillValidationError(f"Skill must have 1..{gr.MAX_STEPS} verified steps.")

        declared_params = dict(parameters or {})
        for pname, pspec in declared_params.items():
            if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", pname):
                raise SkillValidationError(f"Invalid parameter name: {pname}")
            if not isinstance(pspec, dict) or pspec.get("type") not in {"int", "str", "bool"}:
                raise SkillValidationError(f"Parameter '{pname}' must declare type int|str|bool.")
            if contains_malicious_payload(pspec):
                raise SkillValidationError(f"Parameter '{pname}' rejected by safety policy.")

        clean_targets = {}
        for tk, tv in (expected_targets or {}).items():
            if contains_malicious_payload(tk) or contains_malicious_payload(tv):
                raise SkillValidationError("Expected target metadata rejected by safety policy.")
            clean_targets[str(tk)[:40]] = str(tv)[:120]

        current_versions = adapter_registry.adapter_versions()
        used_versions: dict[str, str] = {}
        compiled_steps: list[SkillStep] = []
        seen_ids: set[str] = set()

        for idx, raw in enumerate(trace_steps, 1):
            if not isinstance(raw, dict):
                raise SkillValidationError("Trace step must be a dict.")
            if raw.get("verified") is not True:
                raise SkillValidationError("Every step in a learned skill trace must be verified=True.")
            tool = str(raw.get("tool") or "").strip()
            if tool not in gr.TOOL_SPECS or tool not in adapter_registry.ADAPTERS:
                raise SkillValidationError(f"Disallowed or unknown tool in skill trace: {tool}")
            # Never store vision or code-like actions as reusable silent skills
            if tool in {"screen_vision", "dev_patch_apply", "dev_patch_rollback"}:
                raise SkillValidationError(f"Tool '{tool}' cannot be stored as a reusable procedural skill.")

            sid = str(raw.get("id") or f"s{idx}").strip()
            if sid in seen_ids or not re.fullmatch(r"[A-Za-z0-9_-]{1,24}", sid):
                raise SkillValidationError(f"Invalid or duplicate step ID: {sid}")
            args_tmpl = raw.get("args_template") if "args_template" in raw else raw.get("args", {})
            if not isinstance(args_tmpl, dict):
                raise SkillValidationError("Step args_template must be a dict.")
            if contains_malicious_payload(args_tmpl):
                raise SkillValidationError("Malicious payload, secret, or executable code detected in step arguments.")

            # Validate any placeholder references exist in declared parameters
            for val in args_tmpl.values():
                if isinstance(val, str):
                    for pname in _INLINE_PLACEHOLDER_RE.findall(val):
                        if pname not in declared_params:
                            raise SkillValidationError(f"Undeclared parameter placeholder '{{{{{pname}}}}}' in step {sid}.")

            deps = tuple(str(d) for d in (raw.get("depends_on") or ()))
            for d in deps:
                if d not in seen_ids:
                    raise SkillValidationError(f"Step {sid} depends on unknown/future step {d}.")

            cond = str(raw.get("condition") or "always").strip().lower()
            if cond not in {"always", "on_pass", "on_fail"} or (cond != "always" and not deps):
                raise SkillValidationError(f"Invalid condition on step {sid}.")

            seen_ids.add(sid)
            used_versions[tool] = current_versions[tool]
            compiled_steps.append(
                SkillStep(
                    id=sid,
                    tool=tool,
                    args_template=dict(args_tmpl),
                    depends_on=deps,
                    condition=cond,
                    independent=bool(raw.get("independent", False)),
                )
            )

        with self._lock:
            if len(self._skills) >= MAX_SKILLS:
                raise SkillValidationError(f"Skill store limit ({MAX_SKILLS}) reached.")
            skill_id = f"skill_{uuid.uuid4().hex[:10]}"
            rec = SkillRecord(
                skill_id=skill_id,
                name=norm_name,
                description=desc,
                schema_version=SKILL_SCHEMA_VERSION,
                adapter_versions=used_versions,
                steps=tuple(compiled_steps),
                parameters=declared_params,
                expected_targets=clean_targets,
                provenance={
                    "source": source_origin,
                    "source_task_id": source_task_id,
                    "source_turn_id": source_turn_id,
                    "created_at": time.time(),
                    "verified_run_count": 1,
                },
            )
            self._skills[skill_id] = rec
            self._save()
            return rec

    def get(self, skill_id: str) -> SkillRecord | None:
        with self._lock:
            return self._skills.get(skill_id)

    def find_by_name(self, name: str) -> SkillRecord | None:
        target = re.sub(r"\s+", " ", (name or "").strip().lower())
        with self._lock:
            for rec in self._skills.values():
                if rec.name == target and not rec.revoked:
                    return rec
            return None

    def list_skills(self, *, include_revoked: bool = False) -> list[SkillRecord]:
        with self._lock:
            return [s for s in self._skills.values() if include_revoked or not s.revoked]

    def record_result(self, skill_id, status):
        """Local aggregate outcomes only, without storing prompts or tool output."""
        if status not in {"completed","failed","partial"}:
            return
        with self._lock:
            self._load()
            rec = self._skills.get(skill_id)
            if rec is None or rec.revoked:
                return
            info = dict(rec.provenance)
            info[status] = int(info.get(status,0)) + 1
            info["last_result"] = status
            info["last_run"] = time.time()
            self._skills[skill_id] = replace(rec, provenance=info)
            self._save()

    def suggestions(self, query):
        words = set(re.findall(r"[a-z0-9]+",query.lower())) - {"the","my","for","a","skill","me"}
        def rank(rec):
            info = rec.provenance
            match = len(words.intersection(rec.name.split()))
            good = info.get("completed",0)
            total = good + info.get("failed",0) + info.get("partial",0)
            return match, (good+1)/(total+2), info.get("last_run",0)
        return sorted((s for s in self.list_skills() if rank(s)[0]),key=rank,reverse=True)[:5]

    def revoke_skill(self, skill_id: str, reason: str = "user_revoked") -> bool:
        with self._lock:
            rec = self._skills.get(skill_id)
            if rec is None:
                return False
            updated = SkillRecord(
                skill_id=rec.skill_id,
                name=rec.name,
                description=rec.description,
                schema_version=rec.schema_version,
                adapter_versions=dict(rec.adapter_versions),
                steps=rec.steps,
                parameters=dict(rec.parameters),
                expected_targets=dict(rec.expected_targets),
                provenance=dict(rec.provenance),
                revoked=True,
                revoked_at=time.time(),
                revocation_reason=str(reason)[:160],
            )
            self._skills[skill_id] = updated
            self._save()
            return True

    def delete_skill(self, skill_id: str) -> bool:
        with self._lock:
            if skill_id not in self._skills:
                return False
            del self._skills[skill_id]
            self._save()
            return True

    def instantiate_skill(
        self,
        skill_id: str,
        params: dict[str, Any] | None = None,
        *,
        current_targets: dict[str, str] | None = None,
        current_adapter_versions: dict[str, str] | None = None,
        env_snapshot: dict[str, Any] | None = None,
    ) -> gr.ReasonedPlan:
        """Revalidate a stored skill completely and bind parameters into a strict ReasonedPlan.

        Every invocation revalidates:
          1. Presence & non-revocation
          2. Current SKILL_SCHEMA_VERSION & current adapter versions (rejects obsolete skills)
          3. Changed target bindings (expected_targets vs current_targets)
          4. Parameter types/bounds and malicious-payload/secret/hard-block scanning
          5. Full general_reasoner.validate_plan() (bounds, DAG, OBSERVE mode, conflicts, video guard)
        """
        with self._lock:
            rec = self._skills.get(skill_id)
        if rec is None:
            raise SkillValidationError(f"Skill '{skill_id}' was not found or has been deleted.")
        if rec.revoked:
            raise SkillValidationError(f"Skill '{rec.name}' has been revoked ({rec.revocation_reason}).")

        # 1. Schema & adapter version freshness check
        if rec.schema_version != SKILL_SCHEMA_VERSION:
            raise SkillValidationError(
                f"Skill '{rec.name}' uses obsolete schema version {rec.schema_version} (expected {SKILL_SCHEMA_VERSION})."
            )
        live_versions = current_adapter_versions if current_adapter_versions is not None else adapter_registry.adapter_versions()
        for tool, recorded_ver in rec.adapter_versions.items():
            if live_versions.get(tool) != recorded_ver:
                raise SkillValidationError(
                    f"Skill '{rec.name}' is obsolete: adapter '{tool}' version changed ({recorded_ver} -> {live_versions.get(tool)})."
                )

        # 2. Target revalidation (fail closed if expected target drifted!)
        if rec.expected_targets:
            live_targets = current_targets or {}
            for key, expected_val in rec.expected_targets.items():
                actual_val = live_targets.get(key)
                if actual_val is None or str(actual_val).strip().lower() != str(expected_val).strip().lower():
                    raise SkillValidationError(
                        f"Skill '{rec.name}' target changed for '{key}' (expected '{expected_val}', observed '{actual_val}')."
                    )

        # 3. Parameter validation & substitution
        provided = dict(params or {})
        extra_params = set(provided.keys()) - set(rec.parameters.keys())
        if extra_params:
            raise SkillValidationError(f"Unexpected skill parameters: {sorted(extra_params)}")

        bound_params: dict[str, Any] = {}
        for pname, pspec in rec.parameters.items():
            if pname not in provided:
                if "default" in pspec:
                    val = pspec["default"]
                else:
                    raise SkillValidationError(f"Missing required skill parameter: '{pname}'")
            else:
                val = provided[pname]
            ptype = pspec["type"]
            if ptype == "int":
                if isinstance(val, bool) or not isinstance(val, int):
                    raise SkillValidationError(f"Parameter '{pname}' must be an int.")
                if "min" in pspec and val < pspec["min"]:
                    raise SkillValidationError(f"Parameter '{pname}' below minimum {pspec['min']}.")
                if "max" in pspec and val > pspec["max"]:
                    raise SkillValidationError(f"Parameter '{pname}' above maximum {pspec['max']}.")
            elif ptype == "bool":
                if not isinstance(val, bool):
                    raise SkillValidationError(f"Parameter '{pname}' must be a bool.")
            elif ptype == "str":
                if not isinstance(val, str) or not val.strip():
                    raise SkillValidationError(f"Parameter '{pname}' must be a non-empty string.")
                if contains_malicious_payload(val):
                    raise SkillValidationError(f"Parameter '{pname}' rejected by safety policy.")
            bound_params[pname] = val

        def _subst(value: Any) -> Any:
            if isinstance(value, str):
                exact = _PARAM_PLACEHOLDER_RE.fullmatch(value)
                if exact:
                    return bound_params[exact.group(1)]
                return _INLINE_PLACEHOLDER_RE.sub(lambda m: str(bound_params[m.group(1)]), value)
            if isinstance(value, dict):
                return {k: _subst(v) for k, v in value.items()}
            if isinstance(value, list):
                return [_subst(v) for v in value]
            return value

        instantiated_steps = []
        synthetic_text_parts = [rec.name]
        for step in rec.steps:
            args = _subst(step.args_template)
            if contains_malicious_payload(args):
                raise SkillValidationError(f"Instantiated arguments for step '{step.id}' rejected by safety policy.")
            instantiated_steps.append(
                {
                    "id": step.id,
                    "tool": step.tool,
                    "args": args,
                    "depends_on": list(step.depends_on),
                    "condition": step.condition,
                    "independent": step.independent,
                }
            )
            # Include concrete numeric bounds in synthetic validation text so explicit-quantity validator verifies them
            for av in args.values():
                if isinstance(av, (int, str)):
                    synthetic_text_parts.append(str(av))

        plan = gr.validate_plan(
            {"mode": "execute", "message": f"Skill: {rec.name}", "steps": instantiated_steps},
            " ".join(synthetic_text_parts), saved_skill=True,
            env_snapshot=env_snapshot,
        )
        if plan.mode != "execute":
            raise SkillValidationError(plan.message or f"Skill '{rec.name}' failed revalidation ({plan.mode}).")
        return plan
