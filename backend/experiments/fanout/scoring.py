"""Paired scores and stopping bounds for a fixed panel of equally weighted checks."""
from fractions import Fraction


def compare(panel, before, after):
    """Keys are (question, engine) pairs. Missing/None means unknown."""
    paired = [k for k in panel if before.get(k) is not None and after.get(k) is not None]
    def rate(run):
        return sum(run[k] for k in paired) / len(paired) if paired else None
    return dict(pairs=len(paired), planned=len(panel), before=rate(before), after=rate(after))


def decision(panel, answers, target=Fraction(3, 5)):
    """Only certify a threshold if every completion gives the same decision."""
    if not panel or len(set(panel)) != len(panel):
        raise ValueError("Need a nonempty panel of unique keys")
    hits = sum(answers.get(k) is True for k in panel)
    missing = sum(answers.get(k) is None for k in panel)
    if Fraction(hits, len(panel)) >= target:
        return "met"
    if Fraction(hits + missing, len(panel)) < target:
        return "missed"
    return "unresolved"


def replay(panel, truth, order):
    """Simulated completion ticks. Continue the replay for a full reference verdict."""
    if sorted(order) != list(range(len(panel))):
        raise ValueError("Expected each result exactly once")
    received, first_safe, first_naive = {}, None, None
    for tick, i in enumerate(order, 1):
        received[panel[i]] = truth[panel[i]]
        if first_naive is None and Fraction(sum(received.values()), tick) >= Fraction(3, 5):
            first_naive = tick
        if first_safe is None and decision(panel, received) != "unresolved":
            first_safe = tick
    return dict(order=order, naive_hit_at=first_naive, safe_at=first_safe,
                verdict=decision(panel, received), avoidable_wait_ticks=len(panel)-first_safe)
