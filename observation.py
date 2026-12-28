"""Bounded retries for read-only probes. Never pass an action as a probe."""
import time


def observe(read, matches, cancel=None, *, delays=(0, .08, .18, .35)):
    """Return the matching observation, or None. Binding errors abort immediately."""
    for delay in delays:
        if cancel is not None:
            if cancel.is_set() or (delay and cancel.wait(delay)):
                return None
        elif delay:
            time.sleep(delay)
        sample = read()
        if cancel is not None and cancel.is_set():
            return None
        if matches(sample):
            return sample
    return None
