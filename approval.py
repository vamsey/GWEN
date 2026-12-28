"""Confirmation metadata travels with the existing list-of-lines UI contract."""


class RequiredReview(list):
    """An explicit gate. Display text must never determine whether this is shown."""

    def __init__(self, reason, lines):
        super().__init__(lines)
        self.reason = reason
