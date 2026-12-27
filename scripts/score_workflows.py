#!/usr/bin/env python3
"""Scores for a workflows-v1 run that accuracy alone does not show.

  score_workflows.py runs/<run-id> [runs/<symmetry-run-id>]

decision score   50 * (1 + accuracy - Brier), with the Brier score of the chosen option. This is the Decision Score of the
                 Artificial Analysis Decision Index: 100 is sure and right, 50 is the line, 0 is sure and wrong.
pair rate        share of contrast pairs with every row right. A model that reacts to the topic gets one of the two wrong.
symmetry score   1 when the answer and its probability hold in all forms of a question, 0 when the answer changes, less for
                 a larger move of the margin above chance. This follows AA-Symmetry.
"""
import collections
import json
import sys
from pathlib import Path


def mean(values):
    return sum(values) / len(values) if values else 0.0


def decision_score(answers):
    """`answers` holds (right, probability of the chosen option)."""
    return mean([50 * (1 + right - (probability - right) ** 2) for right, probability in answers])


def pair_rate(rights_by_pair):
    return mean([all(rights) for rights in rights_by_pair.values()])


def symmetry_score(forms_by_question):
    """`forms_by_question` holds, for each question, (chosen option, its probability, number of options) for each form."""
    scores = []
    for forms in forms_by_question.values():
        margins = [(probability - 1 / size) / (1 - 1 / size) for _, probability, size in forms]
        same_choice = len({choice for choice, _, _ in forms}) == 1 and forms[0][0] is not None
        scores.append(1 - (max(margins) - min(margins)) if same_choice else 0.0)
    return 100 * mean(scores)


def load(folder):
    root = Path(__file__).resolve().parent.parent
    suite = json.loads((folder / "run.json").read_text())["config"]["suite"]
    cases = {c["id"]: c for c in map(json.loads, (root / "data/corpus" / suite / "cases.jsonl").open())}
    latest = {r["case_id"]: r for r in map(json.loads, (folder / "results.jsonl").open())}
    return cases, {ident: r["scores"][0] for ident, r in latest.items()}


def tag(case, name):
    return next(t.split(":", 1)[1] for t in case["tags"] if t.startswith(name + ":"))


def report(folder):
    cases, scores = load(folder)
    by_task, pairs = collections.defaultdict(list), collections.defaultdict(lambda: collections.defaultdict(list))
    for ident, score in scores.items():
        task = cases[ident]["task"]
        chance = 1 / len(cases[ident]["questions"][0]["options"])
        by_task[task].append((int(score["correct"]), score.get("confidence") or chance))
        pairs[task][tag(cases[ident], "pair")].append(score["correct"])
    print(f"{'task':8} {'rows':>5} {'accuracy':>9} {'decision':>9} {'pairs':>7}")
    for task, answers in sorted(by_task.items()):
        print(f"{task:8} {len(answers):5} {mean([a[0] for a in answers]):9.1%} {decision_score(answers):9.1f} {pair_rate(pairs[task]):7.1%}")
    everything = [a for answers in by_task.values() for a in answers]
    all_pairs = {(task, pair): rights for task, group in pairs.items() for pair, rights in group.items()}
    print(f"{'all':8} {len(everything):5} {mean([a[0] for a in everything]):9.1%} {decision_score(everything):9.1f} {pair_rate(all_pairs):7.1%}")


def report_symmetry(folder):
    cases, scores = load(folder)
    questions = collections.defaultdict(list)
    for ident, score in scores.items():
        case = cases[ident]
        question = case["questions"][0]
        choice = score.get("label")
        if choice and tag(case, "form") == "letters":
            choice = question["options"][choice].split(":")[0].replace(" ", "_")
        questions[tag(case, "base")].append((choice, score.get("confidence") or 0.0, len(question["options"])))
    print(f"symmetry score {symmetry_score(questions):.1f} on {len(questions)} questions")


if __name__ == "__main__":
    report(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        report_symmetry(Path(sys.argv[2]))
