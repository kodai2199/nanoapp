"""What the tests of kept channels share: a run on a loan from a live instruments of file meters."""


def exp(name):
    return f"keeps:keeps:{name}"


class Outcome:
    """What `run` saw: the result, the events, the refusal if the start was refused."""

    def __init__(self):
        self.result = None
        self.events = []
        self.refused = None
        self.loan = None

    def logs(self):
        return [e.data.get("text") for e in self.events if e.kind == "log"]
