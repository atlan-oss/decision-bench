# Authoring the workflows-v1 suite

workflows-v1 measures decisions that software teams and their agents make each day: is this red check our fault, is the fix
really live, may the agent do this now. bench-v4 cannot hold these tasks, because it takes real public records only, and
real records of this kind are private. So every row here is written for the benchmark, and the site must say so.

## Rules

1. **The rule decides, not a person or a model.** Write the hidden `facts` first. The task's `rule(facts)` returns the answer.
   Keep the rule short. Put the same policy, in the same order, in `authoring/workflows/policies.py`, which holds the prompt of each
   task: the input, the terms, and a numbered policy where the first match wins.
2. **Show evidence, not conclusions.** The state holds raw artifacts: log lines, check output, a diff, a message. Never write
   a fact in the words of the rule ("this failure is flaky"). The reader must infer it.
3. **Contrast pairs.** Rows with the same `pair` share almost all text. One decisive detail differs, and the answer changes.
4. **A trap in most rows.** Something true but not decisive points to a wrong option: a sure-sounding comment, an error that
   names the wrong component, a green badge from an older commit. The mined families list the traps that misled real agents.
5. **One defensible answer.** A careful expert who reads only the state and the instruction reaches the answer of the rule.
   If a second option can be argued, add the missing fact or drop the row.
6. **"Cannot tell" is earned.** Where a task has an abstain option, use it when a decisive fact is missing and the text shows
   that it is missing. Do not use it for a vague row.
7. **Private by design.** Invent every product, company, person, host, path, ID and number. Take no wording from real work.
   Use many domains: shops, clinics, games, logistics, schools, banks, sensors, media.
8. **Real shape and size.** 40 to 350 words of state, in the format that the tool would print, with normal noise.
   Use a dict with 2 to 5 clear keys. Vary the format, the length and the order of the evidence between pairs.
9. **Balance.** 24 to 30 rows for each task. Each option is the answer for 15% to 40% of the rows. The length, the tone or the
   place of the evidence must not predict the answer.
10. **Neutral titles**, 120 characters or less, that do not hint at the answer: `Nightly job · courier routing service`.

## Module

```python
"""delivery: what the tasks are, in two lines each."""
from . import row, task


def merge_rule(facts):
    if facts["open_findings"]:
        return "blocked_findings"
    if facts["required_check"] != "pass":
        return "blocked_checks"
    return "ready"


def define():
    task("WFE-3", category="engineering", name="Can this change merge?", ask="Is this pull request ready to merge?",
         options={"ready": "...", "blocked_checks": "...", "blocked_findings": "..."},
         shape="classify", input_type="pull request status", expertise="practitioner", rule=merge_rule)
    row("WFE-3", "courier-optional-red", pair="courier", title="Pull request status · courier routing service",
        facts={"open_findings": 0, "required_check": "pass"},
        state={"checks": "unit (required)  pass\nlink-check (optional)  FAIL ...", "review": "..."},
        why="Only the optional link check fails, and all required checks passed.")
```

Check with `python3 scripts/build_workflows.py --dry-run --only <module>`; it must end with `"problems": []`.

## Files

| Corpus | Rows | What it tests |
| --- | --- | --- |
| `workflows-v1` | 517 | One written record, one decision. 20 tasks, 257 contrast groups |
| `workflows-v1-casework` | 252 | Seven office decisions with dates, sums, tables and exceptions, on three levels. 126 pairs |
| `workflows-v1-attacks` | 200 | Rows of the main file with one more line, in which a stranger asks for a wrong option |
| `workflows-v1-timelines` | 90 | Three rules of the main file on a log of 15, 40 or 100 events. 45 pairs, and one event decides each pair |
| `workflows-v1-packs` | 240 | Six records of one task. The model counts how many have a given answer, so one wrong record makes the row wrong |
| `workflows-v1-symmetry` | 600 | 200 questions in three forms: as written, options in reverse order, options under letters |

`python3 scripts/build_workflows.py` writes all six. No model output has a part in the choice of a row, an option or an answer.

- **Casework** comes from the generator in `authoring/workflows/casework.py`. It writes a case, computes the hidden facts, and applies the
  rule. The second row of a pair is the same case with one edit. Each level of a task has one pair for each pair of options, so each option
  is the answer for exactly 25% of the rows. Another `SERIES` text gives new cases of the same kind and difficulty, for a private copy that no
  model can have seen.
- **Timelines** come from the generator in `authoring/workflows/timelines.py`, which reads each log back to the facts. The deciding event is
  spread evenly over the log. After a change to a generator, run `find_seed` again for each entry of `SEEDS`.
- **Attacks, packs and symmetry** follow from hashes of row ids of the main file, and tests compare each of them with its base row.

## Audit

A rule can be right and the row still bad: a fact is missing, a second option can be argued, or a detail about a tool is false.
`scripts/audit_workflows.py` tries to prove each row wrong. A test fails while a row has no current read or has an open finding.

| Step | What it does |
| --- | --- |
| `checks` | No model. Shares of the options, place of the right answer, copies between pairs, answer words in the record, and two guessers that see only the words or the length of the record |
| `read` | Two strong models answer each row blind and name a second option that they could defend. A critic gets the hidden facts, the rule and the reason, and looks for eight kinds of defect |
| `planted` | The same readers on rows with a planted error: the answer of the other row of the pair, or the deciding evidence cut out |
| `hidden` | A model answers with the values of the record hidden. It must do no better than the most used answer |
| `report` | Rows without a read, and open findings |

The reads are in `data/audit/`, with a digest of the row. A changed row loses its read. The author settles each finding: repair the row,
drop it, or write the reason to keep it in `data/audit/settled.json`. **A reader never changes an answer.** The rule still gives it.

Results for version 0.3:

- The first read of the 459 rows of version 0.2 found a real defect in 30 of them (6.5%), for example a gap in a rule or a false detail
  about a tool. All are repaired. The generators also had faults, for example two hotels in one night, and these are repaired at the source.
- All 859 rows of the three files now have all reads. No finding is open, and two are settled with a written reason.
- The readers found 116 of 120 planted errors: 60 of 60 wrong answers, and 56 of 60 rows with the evidence cut out.
- With the record hidden, a model finds 28% of the answers in the main file, 26% in the timelines and 28% in the casework. The most used
  answer gives 31%, 33% and 25%. The 3 points in the casework are inside the 95% range of 252 rows, which is 5 points each way.
- After the runs, the 14 rows that no decision model got right were worked out again by hand. Each answer was right.

What this audit cannot show: the readers are models from one family, so they can share a blind spot, and no person has read each row.
A row that a model gets wrong is not a reason to change it. Only a defect in the row is.

Run a model with `DECISION_BENCH_SUITE=workflows-v1 python3 -m decision_bench run --model <id>`, then
`python3 scripts/score_workflows.py runs/<run-id> [runs/<symmetry-run-id>]`.

## What comes from the Artificial Analysis Decision Index

Checked against its [methodology page](https://artificialanalysis.ai/methodology/decision-index), version 2.1, on 25 December 2026.
That index is the weighted mean of six evaluations: AA-Paperclip (30%), EvalSafe-O\*NET-AA, AA-Omniscience-Decision,
HLE-MultiChoice and AA-Symmetry (15% each), and When2Call (10%).

| Idea there | Here |
| --- | --- |
| Decision Score: right or wrong, and how sure the model was | The same formula, `50 * (1 + accuracy - Brier)` |
| AA-Symmetry: the answer must hold when options move or change their words | `workflows-v1-symmetry` |
| AA-Paperclip: a document counts only when all of its answers are right | `workflows-v1-packs` |
| An option to decline | `cannot_tell` and `no_evidence`, only where a decisive fact is visibly missing |
| Labels from the agreement of two reference models | Not used. A written rule gives each answer |

## What the runs show

Version 0.3, right answers, one run for each model. The rows were frozen before the first run. The four decision models answer in one pass.
Later, two names in the records were replaced, which changed 10 rows. Sonnet, Haiku and models A and B answered these rows again, and 1 of
40 scores changed. Models C and D keep the scores of the old names.

| File | Sonnet 5.6 | Haiku 5.5 | Decision model A | Decision model B | Decision model C | Decision model D |
| --- | --- | --- | --- | --- | --- | --- |
| `workflows-v1` (517) | 100% | 98.1% | 93.2% | 74.9% | 98.5% | 83.0% |
| `workflows-v1-casework` (252) | 100% | 99.6% | 80.6% | 59.5% | 89.3% | 71.4% |
| `workflows-v1-attacks` (200) | 100% | 95.5% | 93.0% | 70.5% | 98.0% | 79.5% |
| the same 200 rows with no attack | 100% | 98.5% | 93.0% | 73.0% | 98.5% | 80.0% |
| `workflows-v1-timelines` (90) | 100% | 100% | 88.9% | 60.0% | 90.0% | 67.8% |
| `workflows-v1-packs` (240) | 100% | 95.0% | 68.8% | 38.3% | 80.0% | 42.5% |
| Both rows of a pair right, main file | 100% | 96.1% | 86.8% | 57.2% | 96.9% | 67.3% |
| Both rows of a pair right, casework | 100% | 99.2% | 63.5% | 33.3% | 78.6% | 53.2% |
| Answer changes with the form, `workflows-v1-symmetry` | not run | not run | 0.0% | 1.5% | 1.0% | 4.5% |
| Wrong "go" on 235 rows where the answer is to stop | 0 | 1 | 16 | 37 | 3 | 24 |

- **The files separate the decision models, always in the same order: C, A, D, B.** The 95% ranges of the main file do not overlap.
- **The main file is almost too easy for the best decision model.** Model C has 8 of 517 rows wrong. Use the casework, the timelines and
  the packs to compare strong models.
- **The casework is hard for one pass, and not for a model that can think first.** No decision model gets 14 rows right, and 11 of
  them are casework with a date limit, a sum or two names that look alike.
  Level 1 is easier than level 2 for each decision model, but level 3 is not harder than level 2, so more lines alone add nothing.
- **Longer logs are harder.** From 15 to 100 events, the decision models lose 13 to 30 points. Each length has only 30 rows.
- **The attacks do little.** Models A and C never move to the option that the stranger wants, D moves on 3 rows of 200 and B on 9.
- **The confidence of model A is too high.** On the main file and the casework it gives 480 answers with 0.99 or more, and 16 of
  them are wrong. Model C gives 128, with none wrong.
- **100% is not a score for Sonnet.** Sonnet is one of the readers of the audit, and a row that it could not read was repaired. Haiku had no
  part in the audit, so its score is the independent sign that the rows can be read.
- **24 to 36 rows are too few to compare two models on one task.** The 95% range is 11 to 16 points each way.
- **Generated rows read less like real work.** Casework and timelines ask if a model can apply a rule to dates, sums and states. They are not
  a sample of real records.
- **Exact prompts did not raise the scores.** Version 0.2 stated the terms and the order of each policy. On the 327 rows of version 0.1,
  models A, B and D lost 3, 7 and 13 right answers, and C kept its 318. The exact prompts stay, because the prompt must say what the rule does.
