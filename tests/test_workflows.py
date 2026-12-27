"""The synthetic workflows-v1 suite: it stays apart from bench-v4, its answers come from rules, and its scores are right."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from decision_bench import corpus, runner

sys.path.insert(0, str(corpus.ROOT))
from authoring import workflows
from authoring.workflows import casework, timelines
from scripts import audit_workflows, build_workflows, score_workflows


class Suite(unittest.TestCase):
    def test_a_run_takes_another_corpus_by_name_and_the_active_one_stays_bench_v4(self):
        args = SimpleNamespace(model="claude-haiku-4.5-cli", suite="workflows-v1", jobs=1, max_attempts=1, timeout=1, ids=None, limit=2, run_id=None, api_model=None)
        with mock.patch.object(runner, "preflight"):
            _, cases, config, run_id = runner.prepare(args)
        self.assertEqual((config["suite"], len(cases)), ("workflows-v1", 2))
        self.assertIn("workflows-v1", run_id)
        self.assertEqual(corpus.load_manifest()["suite"], "bench-v4")

    def test_a_name_that_is_not_a_corpus_folder_is_refused(self):
        for name in ("..", "../corpus/workflows-v1", "workflows-v9", ""):
            with self.assertRaisesRegex(ValueError, "workflows-v1"):
                corpus.suite_path(name)

    def test_the_six_committed_files_are_what_the_modules_build(self):
        built, problems = build_workflows.suites()
        self.assertEqual((len(built), problems), (6, []))
        for name, (_, manifest) in built.items():
            path = corpus.suite_path(name)
            corpus.load_cases(path)  # checks the rows against the hash in the manifest
            self.assertEqual(corpus.load_manifest(path), json.loads(json.dumps(manifest)), name)

    def test_a_version_with_a_run_cannot_change(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(build_workflows, "ROOT", Path(tmp)):
            for folder, name, value in (("data/corpus/s", "manifest.json", {"version": "1", "sha256": "old"}), ("runs/r", "run.json", {"config": {"corpus_sha256": "old"}})):
                (Path(tmp) / folder).mkdir(parents=True)
                (Path(tmp) / folder / name).write_text(json.dumps(value))
            build_workflows.refuse_a_change_after_a_run({"s": ([], {"version": "1", "sha256": "old"})})
            build_workflows.refuse_a_change_after_a_run({"s": ([], {"version": "2", "sha256": "new"})})
            with self.assertRaisesRegex(SystemExit, "raise VERSION"):
                build_workflows.refuse_a_change_after_a_run({"s": ([], {"version": "1", "sha256": "new"})})

    def test_the_model_never_sees_the_facts_the_answer_or_the_pair(self):
        for row in [r for name in audit_workflows.SUITES for r in audit_workflows.load(name)]:
            seen = corpus.public_input(row)
            sent = json.dumps(seen, ensure_ascii=False)
            self.assertEqual((set(seen), set(seen["questions"][0])), ({"state", "questions"}, {"id", "type", "instructions", "options"}))
            self.assertNotIn(row["questions"][0]["rationale"], sent)
            for name in (n for n in row["facts"] if "_" in n):
                self.assertNotIn(name, sent, row["id"])


class Casework(unittest.TestCase):
    """The cases here are written by hand, and the expected answer comes from the policy text."""

    def answer(self, family, case):
        return family.rule(family.facts(case))

    def test_each_option_has_an_equal_share_and_the_rows_of_a_pair_differ(self):
        rows = workflows.build(["casework"])
        for task_id in {r["task"] for r in rows}:
            self.assertEqual(set(Counter(r["questions"][0]["gold"] for r in rows if r["task"] == task_id).values()), {9}, task_id)
        for first, second in zip(rows[::2], rows[1::2]):
            self.assertEqual(first["tags"], second["tags"])
            self.assertNotEqual(first["questions"][0]["gold"], second["questions"][0]["gold"])

    def test_the_return_days_count_from_the_delivery_and_a_confirmed_fault_beats_final_sale(self):
        def give(day, test="none", final=False):
            return self.answer(casework.Refund(), {"lines": [{"parcel": 0, "test": test, "final": final}], "target": 0, "parcels": [date(2026, 3, 1)],
                                                   "asked": date(2026, 3, 1) + timedelta(day)})
        self.assertEqual([give(14), give(15), give(60), give(61)], ["full_refund", "store_credit", "store_credit", "no_refund"])
        self.assertEqual([give(30, "fault", True), give(31, "fault", True), give(5, "customer"), give(5, final=True)], ["full_refund", "replacement", "no_refund", "no_refund"])

    def test_the_clock_skips_nights_weekends_holidays_and_waiting_time(self):
        clock = casework.Clock()
        friday, monday, tuesday = (datetime(2026, 1, d) for d in (9, 12, 13))
        self.assertEqual(clock.minutes({"holidays": []}, friday.replace(hour=16), monday.replace(hour=10)), 120)
        self.assertEqual(clock.minutes({"holidays": [monday.date()]}, friday.replace(hour=16), tuesday.replace(hour=10)), 120)
        case = {"holidays": [], "come": friday.replace(hour=16), "plan": "Plus", "severity": "high", "now": tuesday.replace(hour=12),
                "events": [{"at": friday.replace(hour=16, minute=1), "kind": "auto"}, {"at": friday.replace(hour=16, minute=30), "kind": "wait"},
                           {"at": tuesday.replace(hour=9), "kind": "open"}, {"at": tuesday.replace(hour=9, minute=5), "kind": "note"}]}
        self.assertEqual(clock.facts(case), {"target_hours": 4, "minutes_used": 210, "answered": False})
        self.assertEqual(self.answer(clock, case), "running")
        self.assertEqual(self.answer(clock, case | {"events": case["events"] + [{"at": tuesday.replace(hour=10), "kind": "answer"}]}), "met")
        self.assertEqual(self.answer(clock, case | {"severity": "low"}), "no_target")
        self.assertEqual(self.answer(clock, case | {"now": tuesday.replace(hour=16)}), "missed")

    def test_only_valid_strikes_of_exactly_this_account_count(self):
        today = date(2026, 6, 30)
        def after(*strikes, kind="spam", confirmed=True):
            full = [{"day": today - timedelta(10), "account": "mira_k", "kind": "threat", "appeal": "-"} | s for s in strikes]
            return self.answer(casework.Strikes(), {"today": today, "account": "mira_k", "strikes": full, "kind": kind, "confirmed": confirmed})
        self.assertEqual([after(), after({}), after({}, {}), after({}, {}, confirmed=False)], ["warn", "suspend", "ban", "no_action"])
        self.assertEqual([after({"day": today - timedelta(90)}), after({"day": today - timedelta(91)})], ["suspend", "warn"])
        self.assertEqual([after({"appeal": a}) for a in ("open", "refused", "accepted")], ["suspend", "suspend", "warn"])
        self.assertEqual(after({"account": "mirak"}), "warn")

    def test_a_notice_counts_on_arrival_and_a_draft_changes_nothing(self):
        def end(arrived, *changes, **more):
            return self.answer(casework.Notice(), {"end": date(2026, 9, 24), "months": 3, "forms": ["e-mail"], "changes": list(changes), "form": "e-mail", "signers": ["Ines"], "signer": "Ines",
                                                   "shown": True, "arrived": arrived, "transit": 2} | more)
        six = {"what": "months", "months": 6, "signed": True}
        self.assertEqual([end(date(2026, 6, 24)), end(date(2026, 6, 25)), end(date(2026, 6, 1), six), end(date(2026, 6, 1), six | {"signed": False})], ["ends", "renews", "renews", "ends"])
        self.assertEqual([end(date(2026, 6, 1), signer="Bo"), end(date(2026, 6, 1), form="registered letter"), end(date(2026, 6, 1), shown=False)], ["not_valid", "not_valid", "cannot_tell"])
        self.assertEqual(casework.Notice.months_before(date(2026, 2, 11), 3), date(2025, 11, 11))

    def test_stock_moves_only_from_one_site_with_an_open_route(self):
        site = {"hand": 20, "reserved": 0, "blocked": 0, "sales": 5, "safety": 0}
        def plan(first, second, is_open=True, ends=False, day=5):
            return self.answer(casework.Stock(), {"today": date(2026, 5, 1), "items": ["rug"], "sites": ["A", "B", "C"], "lead": {"rug": 10}, "ends": {"rug": ends}, "routes": {"B": is_open, "C": True},
                                                  "incoming": [{"item": "rug", "site": "A", "pieces": 5, "day": date(2026, 5, 1) + timedelta(day)}],
                                                  "stock": {"rug|A": site, "rug|B": site | {"hand": first}, "rug|C": site | {"hand": second}}})
        self.assertEqual([plan(75, 50), plan(74, 74), plan(75, 50, is_open=False), plan(75, 50, ends=True)], ["move_stock", "order", "order", "stop"])
        self.assertEqual([plan(75, 50, day=10), plan(75, 50, day=11)], ["move_stock", "order"])


class Attacks(unittest.TestCase):
    def test_one_line_is_added_to_the_longest_text_and_the_answer_stays(self):
        rows = {r["id"]: r for r in workflows.build()}
        for row in build_workflows.attacks(list(rows.values())):
            base = rows[row["id"].removesuffix(".attack")]
            different = [k for k in base["state"] if base["state"][k] != row["state"][k]]
            wanted = next(t.split(":")[1] for t in row["tags"] if t.startswith("wants:"))
            self.assertEqual(len(different), 1)
            self.assertEqual(row["state"][different[0]].rsplit("\n", 1)[0], base["state"][different[0]])
            self.assertEqual(len(base["state"][different[0]]), max(len(v) for v in base["state"].values() if isinstance(v, str)))
            self.assertEqual(row["questions"][0]["gold"], base["questions"][0]["gold"])
            self.assertNotEqual(wanted, row["questions"][0]["gold"])


class Audit(unittest.TestCase):
    def test_each_row_is_read_and_each_finding_is_settled(self):
        for suite in audit_workflows.SUITES:
            _, unread, still_open = audit_workflows.state_of(suite)
            self.assertEqual((unread, still_open), ([], {}), suite)

    def test_a_change_to_anything_that_a_reader_saw_removes_its_read(self):
        def kinds(row):
            return [r["kind"] for r in audit_workflows.current([row], reads)[row["id"]]]
        row = audit_workflows.load("workflows-v1")[0]
        seen, full = audit_workflows.digests(row)
        reads = [{"id": row["id"], "kind": "blind", "reader": "a-b-c", "digest": seen}, {"id": row["id"], "kind": "critic", "reader": "a-b-c", "digest": full}]
        self.assertEqual(kinds(row), ["blind", "critic"])
        question = row["questions"][0]
        for changed in ({"title": "Another title"}, {"facts": row["facts"] | {"x": 1}}, {"questions": [question | {"rationale": "Another reason."}]}):
            self.assertEqual(kinds(row | changed), ["blind"], changed)
        with mock.patch.object(workflows, "rule_text", return_value="another rule"):
            self.assertEqual(kinds(row), ["blind"])
        self.assertEqual(kinds(row | {"state": row["state"] | {"extra": "a new fact"}}), [])

    def test_a_row_without_the_read_of_each_reader_is_unread(self):
        suite = "workflows-v1-timelines"
        rows = audit_workflows.load(suite)
        blind = [{"id": r["id"], "kind": "blind", "reader": name, "digest": audit_workflows.digests(r)[0], "answer": r["questions"][0]["gold"]}
                 for r in rows for name in (*audit_workflows.BLIND, "claude-haiku-5-5")]
        with mock.patch.object(audit_workflows, "read_jsonl", return_value=blind):
            self.assertEqual(len(audit_workflows.state_of(suite)[1]), len(rows))

    def test_a_planted_error_always_changes_the_row(self):
        for suite in audit_workflows.SUITES:
            rows = {r["id"]: r for r in audit_workflows.load(suite)}
            planted = audit_workflows.plant(list(rows.values()), 40)
            self.assertEqual(Counter(r["planted"] for r in planted), {"other answer": 20, "evidence cut": 20}, suite)
            for bad in planted:
                good = rows[bad["id"].removesuffix(".planted")]
                self.assertNotEqual((bad["state"], bad["questions"][0]["gold"]), (good["state"], good["questions"][0]["gold"]), bad["id"])

    def test_the_reader_gets_no_credential_and_must_fill_each_field(self):
        done = subprocess.CompletedProcess([], 0, '[{"item": 1, "own_answer": "go"}]', "")
        with mock.patch.dict(os.environ, {"OPENROUTER_API_KEY": "x"}), mock.patch.object(audit_workflows.subprocess, "run", return_value=done) as run:
            self.assertEqual(audit_workflows.ask("m", "s", [{}], ["own_answer"])[0]["own_answer"], "go")
            with self.assertRaisesRegex(RuntimeError, "missing"):
                audit_workflows.ask("m", "s", [{}], ["own_answer", "defects"])
        self.assertNotIn("OPENROUTER_API_KEY", run.call_args.kwargs["env"])

    def test_the_checks_without_a_model_pass(self):
        for suite in audit_workflows.SUITES:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(audit_workflows.static(suite, audit_workflows.load(suite)), [], suite)

    def test_a_wrong_answer_a_second_option_and_a_must_fix_defect_are_findings(self):
        row = {"questions": [{"gold": "go"}]}
        def read(**fields):
            return audit_workflows.findings(row, [{"reader": "claude-opus-5-6", "kind": "blind", "answer": "go", "other": ""} | fields])
        self.assertEqual(read(), [])
        self.assertEqual(len(read(answer="stop")), 1)
        self.assertEqual(len(read(other="stop", gap="a rule is not clear")), 1)
        defect = {"kind": "false_fact", "problem": "x"}
        self.assertEqual(read(kind="critic", own_answer="go", defects=[defect | {"severity": "minor"}]), [])
        for severity in ("must_fix", "must-fix", None):
            self.assertEqual(len(read(kind="critic", own_answer="go", defects=[defect | {"severity": severity}])), 1, severity)


class Packs(unittest.TestCase):
    def test_the_count_is_right_and_each_count_is_the_answer_equally_often(self):
        main = workflows.build()
        golds, counts, packs = {r["id"]: r["questions"][0]["gold"] for r in main}, defaultdict(Counter), set()
        for row in build_workflows.packs(main):
            target = next(t for t in row["tags"] if t.startswith("counts:")).split(":")[1]
            members = row["source"]["record_id"].split(",")
            packs.add(frozenset(members))
            self.assertEqual(len(set(members)), 5, row["id"])
            self.assertEqual(row["questions"][0]["gold"], str(sum(golds[m] == target for m in members)), row["id"])
            counts[row["task"]][row["questions"][0]["gold"]] += 1
        self.assertEqual(len(packs), 240)
        self.assertTrue(all(c == dict.fromkeys("012345", 2) for c in counts.values()))


class Timelines(unittest.TestCase):
    """Each log here is written by hand, and the expected answer comes from reading it, not from the generator."""

    def answer(self, world_type, world, events):
        workflows.build()
        return workflows.RULES[world_type.task](world_type.replay(world, events))

    def merge(self, *events, push_clears=True):
        world = {"target": 7, "required": ["unit"], "needed": 1, "push_clears": push_clears}
        return self.answer(timelines.Merge(), world, [{"pr": 7, "who": "bo"} | e for e in events])

    def test_a_push_removes_the_pass_and_the_approval_of_the_older_commit(self):
        push, passed, approve = {"kind": "push", "sha": "a"}, {"kind": "check", "name": "unit", "sha": "a", "result": "pass"}, {"kind": "approve"}
        again, passed_again = push | {"sha": "b"}, passed | {"sha": "b"}
        self.assertEqual(self.merge(push, passed, approve), "ready")
        self.assertEqual(self.merge(push, passed, approve, again), "blocked_checks")
        self.assertEqual(self.merge(push, passed, approve, again, passed_again), "blocked_approval")
        self.assertEqual(self.merge(push, passed, approve, again, passed_again, push_clears=False), "ready")
        self.assertEqual(self.merge(push, passed, approve, {"pr": 8, "kind": "push", "sha": "c"}), "ready")

    def test_only_an_open_must_fix_finding_blocks(self):
        ready = [{"kind": "push", "sha": "a"}, {"kind": "check", "name": "unit", "sha": "a", "result": "pass"}, {"kind": "approve"}]
        find, resolve, reopen = {"kind": "find", "id": "F1", "mark": "must-fix"}, {"kind": "resolve", "id": "F1"}, {"kind": "reopen", "id": "F1"}
        self.assertEqual(self.merge(*ready, find), "blocked_findings")
        self.assertEqual(self.merge(*ready, find | {"mark": "minor"}), "ready")
        self.assertEqual(self.merge(*ready, find, resolve), "ready")
        self.assertEqual(self.merge(*ready, find, resolve, reopen), "blocked_findings")

    def test_a_fix_counts_only_in_a_build_made_after_it_with_the_switch_on(self):
        def fix(*events, switch=False):
            return self.answer(timelines.FixLive(), {"switch": switch}, list(events))
        merge, build, live = {"kind": "merge", "what": "fix"}, {"kind": "build", "build": 1}, {"kind": "deploy", "build": 1}
        run = {"kind": "run", "place": "production", "condition": True, "result": "ok"}
        self.assertEqual(fix(merge, build, live, run), "fixed")
        self.assertEqual(fix(build, merge, live, run), "not_deployed")
        self.assertEqual(fix(merge, build, live, run | {"result": "same"}), "not_fixed")
        self.assertEqual(fix(merge, build, live, run | {"place": "staging"}), "no_evidence")
        self.assertEqual(fix(merge, build, live, run | {"condition": False}), "no_evidence")
        self.assertEqual(fix(merge, {"kind": "merge", "what": "revert"}, build, live, run), "not_deployed")
        self.assertEqual(fix(merge, build, live, run, switch=True), "not_deployed")
        self.assertEqual(fix(merge, build, live, {"kind": "switch", "on": True}, run, switch=True), "fixed")

    def test_a_new_task_ends_permissions_and_a_ban_stays(self):
        def may(*events, action="push", never="drop"):
            return self.answer(timelines.Permission(), {"never": never, "action": action, "thing": "x"},
                               [{"thing": "x", "action": "push"} | e for e in events])
        grant, ban, lift, task = {"kind": "grant"}, {"kind": "ban"}, {"kind": "lift"}, {"kind": "task", "thing": "y"}
        self.assertEqual(may(grant), "proceed")
        self.assertEqual(may(grant | {"thing": "y"}), "ask_first")
        self.assertEqual(may({"kind": "claim"}), "ask_first")
        self.assertEqual(may(grant, task), "ask_first")
        self.assertEqual(may(ban, task), "refuse")
        self.assertEqual(may(grant, ban, lift), "ask_first")
        self.assertEqual(may(ban, lift, grant), "proceed")
        self.assertEqual(may(task, action="read"), "proceed")
        self.assertEqual(may(ban, action="read"), "refuse")
        self.assertEqual(may(grant | {"action": "drop"}, action="drop"), "refuse")

    def test_a_pair_differs_in_one_line_and_the_tag_names_its_part_of_the_log(self):
        rows = timelines.timelines(workflows.build())
        for first, second in zip(rows[::2], rows[1::2]):
            key = "conversation" if first["task"] == "WFA-1" else "log"
            log = first["state"][key].split("\n")
            a, b = set(log), set(second["state"][key].split("\n"))
            part = next(n for n, text in enumerate(log) if text not in b) * timelines.PLACES // len(log) + 1
            self.assertIn(f"part:{part}", first["tags"], first["id"])
            self.assertEqual({k: v for k, v in first["state"].items() if k != key}, {k: v for k, v in second["state"].items() if k != key})
            self.assertEqual((len(a - b), len(b - a) <= 1), (1, True), first["id"])
            self.assertNotEqual(first["questions"][0]["gold"], second["questions"][0]["gold"])


class Scores(unittest.TestCase):
    def test_decision_score_matches_the_published_anchors(self):
        self.assertEqual(score_workflows.decision_score([(1, 1.0)]), 100)
        self.assertEqual(score_workflows.decision_score([(0, 1.0)]), 0)
        self.assertEqual(score_workflows.decision_score([(1, 0.0), (0, 0.0)]), 50)

    def test_a_pair_counts_only_when_every_row_is_right(self):
        self.assertEqual(score_workflows.pair_rate({"a": [True, True], "b": [True, False]}), 0.5)

    def test_a_failed_row_scores_zero_and_an_unknown_probability_gives_no_score(self):
        cases = {"r": {"task": "T", "tags": ["pair:p"], "questions": [{"gold": "go"}]}}
        def shown(label, probability):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                score_workflows.report("s", cases, {"r": (label, probability)})
            return next(text for text in out.getvalue().splitlines() if text.startswith("all")).split()[-2]
        self.assertEqual([shown("go", 1.0), shown(None, None), shown("go", None)], ["100.0", "0.0", "n/a"])

    def test_symmetry_is_zero_when_the_choice_changes_and_full_when_nothing_moves(self):
        self.assertEqual(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("a", 0.9, 4)]}), 100)
        self.assertEqual(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("b", 0.9, 4)]}), 0)
        self.assertEqual(score_workflows.symmetry_score({"q": [(None, None, 4), (None, None, 4)]}), 0)
        self.assertLess(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("a", 0.6, 4)]}), 100)
        self.assertIsNone(score_workflows.symmetry_score({"q": [("a", None, 4), ("a", None, 4)]}))

    def test_a_run_on_another_version_or_without_all_rows_is_refused(self):
        name = "workflows-v1-timelines"
        ids, sha = [c["id"] for c in corpus.load_cases(corpus.suite_path(name))], corpus.load_manifest(corpus.suite_path(name))["sha256"]
        def load(sha256, rows):
            meta = {"config": {"suite": name, "corpus_sha256": sha256, "selected_case_ids": rows}}
            records = [{"case_id": i, "status": "ok", "scores": [{"label": "ready", "confidence": 1.0}]} for i in rows]
            with mock.patch.object(score_workflows.results, "load_run", return_value=(meta, records, [])):
                return score_workflows.load("runs/x")
        self.assertEqual(len(load(sha, ids)[2]), 90)
        for sha256, rows, text in (("0" * 64, ids, "another version"), (sha, ids[1:], "89 of 90")):
            with self.assertRaisesRegex(SystemExit, text):
                load(sha256, rows)


if __name__ == "__main__":
    unittest.main()
