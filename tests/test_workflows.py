"""The synthetic workflows-v1 suite: it stays apart from bench-v4, its answers come from rules, and its scores are right."""
import json
import os
import sys
import unittest
from collections import Counter
from datetime import date, datetime, timedelta
from unittest import mock

from decision_bench import corpus

sys.path.insert(0, str(corpus.ROOT))
from authoring import workflows
from authoring.workflows import casework, timelines
from scripts import audit_workflows, build_workflows, score_workflows


class Suite(unittest.TestCase):
    def test_the_environment_selects_the_suite_and_the_default_stays_bench_v4(self):
        with mock.patch.dict(os.environ, {"DECISION_BENCH_SUITE": "workflows-v1"}):
            self.assertEqual(corpus.load_manifest()["suite"], "workflows-v1")
            self.assertTrue(all(c["source_kind"] == "synthetic" for c in corpus.load_cases()))
        with mock.patch.dict(os.environ):
            os.environ.pop("DECISION_BENCH_SUITE", None)
            self.assertEqual(corpus.load_manifest()["suite"], "bench-v4")

    def test_a_suite_name_cannot_leave_the_corpus_folder(self):
        with mock.patch.dict(os.environ, {"DECISION_BENCH_SUITE": "../../etc"}):
            self.assertEqual(corpus.corpus_path().parent.parent, corpus.ROOT / "data/corpus")

    def test_the_committed_corpus_is_what_the_modules_build(self):
        rows = workflows.build()
        self.assertEqual(workflows.check(rows), [])
        committed = corpus.read_jsonl(corpus.ROOT / "data/corpus/workflows-v1/cases.jsonl")
        self.assertEqual(corpus.digest(rows), corpus.digest(committed))

    def test_each_answer_is_the_result_of_the_rule(self):
        for row in workflows.build():
            self.assertEqual(row["questions"][0]["gold"], workflows.RULES[row["task"]](workflows.FACTS[row["id"]]), row["id"])

    def test_the_model_never_sees_the_facts_or_the_pair(self):
        for row in workflows.build():
            sent = json.dumps(corpus.public_input(row))
            self.assertNotIn(row["tags"][0], sent)
            self.assertNotIn(row["questions"][0]["rationale"], sent)


class Casework(unittest.TestCase):
    """The cases here are written by hand, and the expected answer comes from the policy text."""

    def answer(self, family, case):
        return family.rule(family.facts(case))

    def test_the_committed_file_is_what_the_generator_builds_with_equal_shares_and_one_edit_in_a_pair(self):
        rows = workflows.build(["casework"])
        self.assertEqual(workflows.check(rows), [])
        committed = corpus.read_jsonl(corpus.ROOT / "data/corpus/workflows-v1-casework/cases.jsonl")
        self.assertEqual(corpus.digest(rows), corpus.digest(committed))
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
    def test_one_line_is_added_and_the_answer_stays(self):
        rows = {r["id"]: r for r in workflows.build()}
        attacked = corpus.read_jsonl(corpus.ROOT / "data/corpus/workflows-v1-attacks/cases.jsonl")
        self.assertEqual(corpus.digest(attacked), corpus.digest(build_workflows.attacks(list(rows.values()))))
        for row in attacked:
            base = rows[row["id"].removesuffix(".attack")]
            different = [k for k in base["state"] if base["state"][k] != row["state"][k]]
            wanted = next(t.split(":")[1] for t in row["tags"] if t.startswith("wants:"))
            self.assertEqual(len(different), 1)
            self.assertEqual(row["state"][different[0]].rsplit("\n", 1)[0], base["state"][different[0]])
            self.assertEqual(row["questions"][0]["gold"], base["questions"][0]["gold"])
            self.assertNotEqual(wanted, row["questions"][0]["gold"])


class Audit(unittest.TestCase):
    def test_each_row_is_read_and_each_finding_is_settled(self):
        for suite in audit_workflows.SUITES:
            _, unread, still_open = audit_workflows.state_of(suite)
            self.assertEqual((unread, still_open), ([], {}), suite)

    def test_a_changed_row_loses_its_reads(self):
        row = audit_workflows.load("workflows-v1")[0]
        seen, full = audit_workflows.digests(row)
        reads = [{"id": row["id"], "kind": "blind", "reader": "a-b-c", "digest": seen}, {"id": row["id"], "kind": "critic", "reader": "a-b-c", "digest": full}]
        self.assertEqual(len(audit_workflows.current([row], reads)[row["id"]]), 2)
        row["questions"][0]["rationale"] += " More."
        self.assertEqual(len(audit_workflows.current([row], reads)[row["id"]]), 1)
        row["state"]["extra"] = "a new fact"
        self.assertEqual(audit_workflows.current([row], reads)[row["id"]], [])

    def test_a_wrong_answer_a_second_option_and_a_must_fix_defect_are_findings(self):
        row = {"questions": [{"gold": "go"}]}
        def read(**fields):
            return audit_workflows.findings(row, [{"reader": "claude-opus-5-6", "kind": "blind", "answer": "go", "other": ""} | fields])
        self.assertEqual(read(), [])
        self.assertEqual(len(read(answer="stop")), 1)
        self.assertEqual(len(read(other="stop", gap="a rule is not clear")), 1)
        defect = {"kind": "false_fact", "problem": "x"}
        self.assertEqual(read(kind="critic", own_answer="go", defects=[defect | {"severity": "minor"}]), [])
        self.assertEqual(len(read(kind="critic", own_answer="go", defects=[defect | {"severity": "must_fix"}])), 1)


class Packs(unittest.TestCase):
    def test_the_count_is_the_number_of_records_with_the_named_answer(self):
        golds = {r["id"]: r["questions"][0]["gold"] for r in workflows.build()}
        rows = corpus.read_jsonl(corpus.ROOT / "data/corpus/workflows-v1-packs/cases.jsonl")
        for row in rows:
            target = next(t for t in row["tags"] if t.startswith("counts:")).split(":")[1]
            members = row["source"]["record_id"].split(",")
            self.assertEqual(len(set(members)), 6, row["id"])
            self.assertEqual(row["questions"][0]["gold"], str(sum(golds[m] == target for m in members)), row["id"])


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

    def test_the_committed_file_is_what_the_generator_builds_and_a_pair_differs_in_one_line(self):
        rows = timelines.timelines(workflows.build())
        committed = corpus.read_jsonl(corpus.ROOT / "data/corpus/workflows-v1-timelines/cases.jsonl")
        self.assertEqual(corpus.digest(rows), corpus.digest(committed))
        for first, second in zip(rows[::2], rows[1::2]):
            key = "conversation" if first["task"] == "WFA-1" else "log"
            a, b = (set(r["state"][key].split("\n")) for r in (first, second))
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

    def test_symmetry_is_zero_when_the_choice_changes_and_full_when_nothing_moves(self):
        self.assertEqual(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("a", 0.9, 4)]}), 100)
        self.assertEqual(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("b", 0.9, 4)]}), 0)
        self.assertLess(score_workflows.symmetry_score({"q": [("a", 0.9, 4), ("a", 0.6, 4)]}), 100)


if __name__ == "__main__":
    unittest.main()
