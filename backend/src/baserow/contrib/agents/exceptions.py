class UnknownAgentCapability(Exception):
    """The capability isn't `chat`, `approve` or `continue`."""


class AgentParticipationInvalid(Exception):
    """A participation rule that can't be saved: which part and why."""

    def __init__(self, field: str, message: str):
        self.field = field
        self.message = message
        super().__init__(message)


class AgentRuleLeavesNoApprover(Exception):
    """The rule would leave tool calls that ask first with nobody to decide."""
