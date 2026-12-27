"""The lessons bench's score (tools/bench.py --judge): out of 100, counted from what the judge and
the checks said, never asked of the AI (its mark would change from one time to the next).

- the share of good cards: one the judge says misread, wrong or invented counts 0, one unclear a
  half; each thing missing counts as one more card, bad;
- less 10 for each check failed (the voice, the note types, expect.json…);
- 0 when the AI made no cards.

As fair as the judge, which misses some problems and sees others that aren't: a few points
between two runs mean nothing, a lesson's several tries (--times) say more than one."""

from bench_judge import SERIOUS

FAILED_CHECK = 10


def try_score(kept: dict) -> float | None:
    """One try's, from what run.json keeps of it; None when it can't be told: not tried (the
    budget), not judged, the bench's own fault."""
    if "error" in kept:
        return None if kept.get("fault") or kept["error"].startswith("not tried") else 0.0
    judged = kept.get("judged", {})
    if "problems" not in judged:
        return None
    lost: dict[int, float] = {}  # by card: said twice, lost once
    missing = 0
    for problem in judged["problems"]:
        if problem["kind"] == "missing":
            missing += 1
        else:
            worth = 1.0 if problem["kind"] in SERIOUS else 0.5
            lost[problem["card"]] = max(lost.get(problem["card"], 0), worth)
    asked = kept["cards"] + missing
    good = 100 * max(0, kept["cards"] - sum(lost.values())) / asked if asked else 0
    # (the judge's own are among the checks: already counted)
    failed = sum(ok is False and not what.startswith("judge: ") for ok, what in kept["checks"])
    return max(0.0, good - FAILED_CHECK * failed)


def scores(lessons: dict[str, dict]) -> dict[str, int]:
    """Each lesson's in a run (run.json's "lessons"), its tries' mean; none for a run not judged."""
    if not any("problems" in kept.get("judged", {}) for kept in lessons.values()):
        return {}
    tries: dict[str, list[float]] = {}
    for name, kept in lessons.items():
        if (score := try_score(kept)) is not None:
            tries.setdefault(name.split("~")[0], []).append(score)
    return {name: round(sum(all_) / len(all_)) for name, all_ in tries.items()}


def mean(of: dict[str, int]) -> int | None:
    return round(sum(of.values()) / len(of)) if of else None


def overall(marks: dict[str, int], before: dict[str, int]) -> tuple[int | None, str]:
    """The run's score, and what it is the mean of: compared with the run before over the lessons
    judged in both alone."""
    both = marks.keys() & before.keys()
    now, then = (mean({name: of[name] for name in both}) for of in (marks, before))
    said = f"the mean of {len(marks)} lessons"
    return mean(marks), said + (f"; {now} against {then} before for the {len(both)} judged then too" if both else "")
