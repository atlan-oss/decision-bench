"""The verdict for a candidate model against the model in use (the incumbent), on the rows both answered.

Rows where the two give the same answer add nothing to the gap between them, so only the rows where the answers
differ need a trusted label. The margin is the loss the owner accepts, fixed before the run.
"""
import math

ONE_SIDED_95 = 1.645
ORDER = ("BETTER", "NOT WORSE", "NOT DECIDED", "WORSE")


def compare(incumbent, candidate, margin=3.0):
    """Verdict from two runs' predictions by row id.

    gap is the candidate's errors per 100 decisions minus the incumbent's; low and high are its one-sided 95% bounds.
    NOT WORSE means the loss, if there is one, is reliably inside the margin, so a small reliable loss is NOT WORSE.
    rows_to_decide is the number of rows at which the same rates would give a verdict.
    """
    shared = incumbent.keys() & candidate.keys()
    if not shared:
        raise ValueError("the two runs share no rows")
    rows = len(shared)
    differ = broke = fixed = 0
    for row in shared:
        ours, theirs = incumbent[row], candidate[row]
        differ += ours.get("answer") != theirs.get("answer")
        broke += bool(ours.get("correct")) and not theirs.get("correct")
        fixed += bool(theirs.get("correct")) and not ours.get("correct")
    net = (broke - fixed) / rows
    variance = (broke + fixed) / rows - net ** 2
    reach = ONE_SIDED_95 * math.sqrt(variance / rows)
    low, high = 100 * (net - reach), 100 * (net + reach)
    if high < 0:
        verdict = "BETTER"
    elif high < margin:
        verdict = "NOT WORSE"
    elif low > 0:
        verdict = "WORSE"
    else:
        verdict = "NOT DECIDED"
    distance = margin / 100 - net if net < margin / 100 else net
    undecided = verdict == "NOT DECIDED" and distance
    return {"verdict": verdict, "rows": rows, "differ": differ, "broke": broke, "fixed": fixed, "gap": 100 * net,
            "low": low, "high": high,
            "rows_to_decide": math.ceil(variance * (ONE_SIDED_95 / distance) ** 2) if undecided else None}
