"""Decision Bench workflows-v1: synthetic records for decisions that software teams and their agents make each day.

This suite is separate from bench-v4, which holds real public records only. Here every record is written for the
benchmark. The kinds of decision, and the mistakes that make each one hard, come from a private review of real
agent work; no text, name, number or identifier from that work is in a row.

How a row gets its answer: the author states the hidden `facts` of a situation, and the task's `rule` function
turns the facts into the answer. No model writes, picks or corrects an answer. The `state` shows the evidence for
the facts as raw artifacts (log lines, check output, diffs), never the facts or the conclusion.

Rows come in contrast pairs: two rows with the same `pair` share almost all of their text, and one decisive
detail changes the answer. A model that reacts to the topic and not to the evidence gets one of the two wrong.
"""
from __future__ import annotations

import collections
import inspect
from importlib import import_module

from .. import bench
from .policies import POLICIES

SUITE = "workflows-v1"
VERSION = "0.3"
DATASET = "workflows-synthetic"
MODULES = ["delivery", "incidents", "review", "agents", "findings", "requests", "logs"]
PREFIXES = ("WFE", "WFI", "WFR", "WFA", "WFL", "WFC")
RULES = {}
FACTS = {}


def task(ident, *, rule, **labels):
    """Register a task as in `bench.task`, with its prompt from `policies.py` and its rule: `rule(facts) -> option key`."""
    bench.task(ident, instruction=POLICIES[ident], modality="text", contamination="low", label_origin="derived by rule", **labels)
    RULES[ident] = rule


def row(task_id, key, *, pair, title, facts, state, why, tags=()):
    """Register a record. `why` names the evidence in the state that settles the answer."""
    gold = RULES[task_id](facts)
    bench.row(task_id, key, title=title, state=state, gold=gold, rationale=why, tags=[f"pair:{pair}", *tags], source={
        "dataset_id": DATASET, "dataset": "Decision Bench workflows-v1", "license": "MIT", "citation": "",
        "url": "https://github.com/atlan-oss/decision-bench/tree/main/authoring/workflows",
        "record_id": f"{task_id}/{key}", "original_label": gold, "labelled_by": "the written rule for the task"})
    FACTS[bench.ROWS[-1]["id"]] = facts


def rule_text(task_id):
    return inspect.getsource(RULES[task_id])


def define(modules=None):
    for registry in (bench.TASKS, bench.ROWS, bench.DATASETS, RULES, FACTS):
        registry.clear()
    bench.dataset(
        id=DATASET, name="Decision Bench workflows-v1", tasks=[f"{prefix}-{n}" for prefix in PREFIXES for n in range(1, 10)], license="MIT", content_license="MIT",
        homepage="https://github.com/atlan-oss/decision-bench",
        license_url="https://github.com/atlan-oss/decision-bench/blob/main/LICENSE",
        content="Synthetic work artifacts written for this benchmark.", content_terms="Written for this repository.",
        labelled_by="the written rule for each task, applied to the hidden facts of the row",
        changes="None: the rows were written in this form.", selection="All rows that pass the checks.",
        citation="Decision Bench contributors, workflows-v1, 2026.",
        bibtex="@misc{workflowsv1, title={Decision Bench workflows-v1}, year={2026}}")
    for name in modules or MODULES:
        import_module(f"{__name__}.{name}").define()
    bench.DATASETS[DATASET]["tasks"] = sorted(bench.TASKS)


def build(modules=None):
    define(modules)
    for item in bench.ROWS:
        item.update(suite=SUITE, source_kind="synthetic",
                    provenance="Synthetic record written for this benchmark. The answer comes from the written rule for the task.")
    return list(bench.ROWS)


def check(rows):
    """The bench-v4 checks, plus contrast pairs: each pair has two or more rows and at least two answers."""
    problems = bench.check(rows)
    pairs = collections.defaultdict(set)
    sizes = collections.Counter()
    for item in rows:
        key = (item["task"], item["tags"][0])
        pairs[key].add(item["questions"][0]["gold"])
        sizes[key] += 1
    problems += [f"{task_id} {pair}: a pair needs two rows with different answers"
                 for (task_id, pair), golds in pairs.items() if sizes[(task_id, pair)] < 2 or len(golds) < 2]
    return problems
