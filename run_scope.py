"""Per-request cooperative limits, shared by nested GWEN adapters and model calls."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from execution_policy import Ledger
import math
import time

_current = ContextVar("gwen_run", default=None)


def current():
    return _current.get()


@contextmanager
def bind(scope):
    token = _current.set(scope)
    try:
        yield scope
    finally:
        _current.reset(token)


@dataclass
class Scope:
    event: object
    pause: object
    budget: object
    started: float = field(default_factory=time.monotonic)
    tokens: int = 0
    cost: float = 0.0
    unpriced: int = 0
    estimated: int = 0
    calls: int = 0
    steps: int = 0
    revisions: int = 0
    reason: str = ""
    active_tab: object | None = None
    fallback_approval: object | None = field(default=None, repr=False)
    fallback_provider: str = ""
    ledger: Ledger = field(default_factory=Ledger, repr=False)

    def remaining(self):
        return max(0., self.started + self.budget.max_seconds - time.monotonic())

    def is_set(self):
        if self.event.is_set():
            return True
        if not self.remaining():
            self.reason = "Deadline reached."
        if self.tokens > self.budget.max_tokens:
            self.reason = "Model token limit exceeded."
        if self.cost > self.budget.max_cost_usd:
            self.reason = "Reported cost limit exceeded."
        return bool(self.reason)

    def wait(self, timeout=None):
        duration = self.remaining()
        if timeout is not None:
            duration = min(duration, timeout)
        return self.is_set() or self.event.wait(duration) or self.is_set()

    def set(self):
        self.event.set()

    def checkpoint(self):
        while self.pause is not None and self.pause.is_set() and not self.wait(.05):
            pass
        if self.is_set():
            raise InterruptedError(self.reason or "Stopped.")

    def action(self):
        self.checkpoint()
        if self.steps >= self.budget.max_steps:
            self.reason = "Action limit reached."
            raise InterruptedError(self.reason)
        self.steps += 1

    def model(self):
        self.checkpoint()
        if self.tokens >= self.budget.max_tokens or self.cost >= self.budget.max_cost_usd:
            self.reason = "Model budget exhausted."
            raise InterruptedError(self.reason)
        self.calls += 1

    def charge(self, usage, fallback, local=False):
        usage = usage if isinstance(usage, dict) else {}
        total = usage.get("total_tokens")
        if type(total) is not int or total <= 0:
            total = max(1, (len(str(fallback)) + 3) // 4)
            self.estimated += 1
        self.tokens += total
        cost = usage.get("cost")
        if type(cost) in (float, int) and math.isfinite(cost) and cost >= 0:
            self.cost += cost
        elif not local:
            self.unpriced += 1

    def stats(self):
        return dict(tokens=self.tokens, reported_usd=self.cost, unpriced_calls=self.unpriced,
                    estimated_calls=self.estimated, calls=self.calls, steps=self.steps,
                    revisions=self.revisions, elapsed_s=round(time.monotonic()-self.started, 3))


def action():
    if current():
        current().action()


def dispatch(tool, args, execute, *, read_only=False):
    """One effect boundary for specialist executors sharing the current turn."""
    scope = current()
    if scope is None or read_only:
        return execute()
    scope.checkpoint()
    if not scope.ledger.reserve(tool, args):
        scope.reason = "Stopped before repeating an action."
        raise InterruptedError(scope.reason)
    try:
        result = execute()
    except BaseException:
        scope.ledger.finish(tool, args, "uncertain")
        raise
    if isinstance(result, tuple):
        verified = result[0] is True
    elif isinstance(result, dict):
        verified = result.get("verified", result.get("ok")) is True
    else:
        verified = getattr(result, "ok", None) is True
    scope.ledger.finish(tool, args, "verified" if verified else "uncertain")
    return result
