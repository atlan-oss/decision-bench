"""The verdict for a candidate model against the model in use, from the rows both answered."""
import io
import unittest
from contextlib import redirect_stdout

from decision_bench import __main__ as cli
from decision_bench import verdict


def run(right, answers=None):
    """Predictions by row id: right[i] says if row i is correct; answers[i] overrides the answer text."""
    return {f"r{i}": {"answer": (answers or {}).get(i, "gold" if ok else "wrong"), "correct": ok}
            for i, ok in enumerate(right)}


class Verdict(unittest.TestCase):
    def test_the_same_answers_on_every_row_are_not_worse(self):
        incumbent = run([i % 10 != 0 for i in range(1000)])
        out = verdict.compare(incumbent, dict(incumbent))
        self.assertEqual((out["verdict"], out["differ"], out["gap"]), ("NOT WORSE", 0, 0.0))

    def test_a_candidate_that_fixes_many_rows_and_breaks_few_is_better(self):
        incumbent = run([i % 10 != 0 for i in range(1000)])
        candidate = run([i % 10 != 0 or i % 20 == 0 for i in range(1000)])
        out = verdict.compare(incumbent, candidate)
        self.assertEqual(out["verdict"], "BETTER")
        self.assertEqual(out["differ"], 50)
        self.assertAlmostEqual(out["gap"], -5.0)
        self.assertLess(out["high"], 0)

    def test_a_candidate_that_breaks_many_rows_is_worse(self):
        incumbent = run([i % 10 != 0 for i in range(1000)])
        candidate = run([i % 10 != 0 and i % 7 != 0 for i in range(1000)])
        out = verdict.compare(incumbent, candidate)
        self.assertEqual(out["verdict"], "WORSE")
        self.assertGreater(out["low"], 0)

    def test_few_rows_do_not_decide_and_the_verdict_says_how_many_would(self):
        incumbent = run([i % 5 != 0 for i in range(60)])
        candidate = run([i % 5 != 1 for i in range(60)])
        out = verdict.compare(incumbent, candidate)
        self.assertEqual(out["verdict"], "NOT DECIDED")
        self.assertGreater(out["rows_to_decide"], 60)

    def test_a_small_reliable_loss_inside_the_margin_is_not_worse_and_outside_it_is_worse(self):
        incumbent = run([True] * 2000)
        candidate = run([i % 100 != 0 for i in range(2000)])
        self.assertEqual(verdict.compare(incumbent, candidate, margin=3)["verdict"], "NOT WORSE")
        self.assertEqual(verdict.compare(incumbent, candidate, margin=0.5)["verdict"], "WORSE")

    def test_rows_with_the_same_answer_do_not_move_the_gap_in_errors(self):
        incumbent, candidate = [i % 4 != 0 for i in range(200)], [i % 4 != 1 for i in range(200)]
        short = verdict.compare(run(incumbent), run(candidate))
        shared_wrong = [False] * 300
        long = verdict.compare(run(incumbent + shared_wrong), run(candidate + shared_wrong))
        self.assertEqual(long["differ"], short["differ"])
        self.assertAlmostEqual(long["gap"] * long["rows"], short["gap"] * short["rows"])

    def test_two_different_wrong_answers_need_a_label_but_do_not_move_the_gap(self):
        incumbent = run([False] * 10 + [True] * 90)
        candidate = run([False] * 10 + [True] * 90, answers={i: "other wrong" for i in range(10)})
        out = verdict.compare(incumbent, candidate)
        self.assertEqual((out["differ"], out["gap"]), (10, 0.0))

    def test_a_row_the_candidate_did_not_answer_is_an_error_and_a_row_it_never_got_is_left_out(self):
        incumbent = run([True] * 100)
        candidate = run([True] * 100)
        candidate["r0"] = {"answer": None, "correct": False}
        del candidate["r1"]
        out = verdict.compare(incumbent, candidate)
        self.assertEqual((out["rows"], out["differ"]), (99, 1))
        self.assertGreater(out["gap"], 0)

    def test_the_rows_to_decide_are_enough_when_the_candidate_is_heading_for_worse(self):
        def runs(copies):
            incumbent = run(([True] * 8 + [False] * 4 + [True] * 188) * copies)
            candidate = run(([False] * 8 + [True] * 4 + [True] * 188) * copies)
            return verdict.compare(incumbent, candidate)
        once = runs(1)
        self.assertEqual((once["verdict"], once["rows_to_decide"]), ("NOT DECIDED", 404))
        self.assertEqual((runs(2)["verdict"], runs(3)["verdict"]), ("NOT DECIDED", "WORSE"))

    def test_an_image_row_that_a_model_got_without_its_image_is_left_out(self):
        incumbent, candidate = run([True] * 100), run([True] * 100)
        incumbent["r0"] = {"answer": "gold", "correct": True, "task": "DSN-1", "images_sent": 1}
        candidate["r0"] = {"answer": "wrong", "correct": False, "task": "DSN-1", "images_sent": 0}
        candidate["r1"] = {"answer": "wrong", "correct": False, "task": "DSN-1", "images_sent": 1}
        out = verdict.compare(incumbent, candidate)
        self.assertEqual((out["rows"], out["differ"]), (99, 1))

    def test_the_rows_to_leave_out_are_not_compared(self):
        incumbent, candidate = run([True] * 100), run([False] * 2 + [True] * 98)
        out = verdict.compare(incumbent, candidate, leave_out={"r0"})
        self.assertEqual((out["rows"], out["differ"]), (99, 1))


class CompareCommand(unittest.TestCase):
    def test_the_published_board_gets_a_verdict_for_each_candidate_against_the_model_in_use(self):
        printed = io.StringIO()
        with redirect_stdout(printed):
            code = cli.main(["compare", "--incumbent", "gemini-3.5-flash", "--candidates", "drex-max, nova-micro-v1"])
        lines = printed.getvalue().splitlines()
        self.assertEqual(code, 0)
        self.assertTrue(any("drex-max" in line and "NOT WORSE" in line for line in lines), printed.getvalue())
        self.assertTrue(any("nova-micro-v1" in line and "WORSE" in line and "NOT WORSE" not in line for line in lines))

    def test_a_partial_run_is_marked_and_shows_how_many_rows_it_was_compared_on(self):
        printed = io.StringIO()
        with redirect_stdout(printed):
            cli.main(["compare", "--incumbent", "gemini-3.5-flash", "--candidates", "tev1-4b-experimental,drex-max"])
        partial, full = (next(line for line in printed.getvalue().splitlines() if line.startswith(model))
                         for model in ("tev1-4b-experimental", "drex-max"))
        self.assertIn("partial or older corpus", partial)
        self.assertNotIn("partial or older corpus", full)
        rows = lambda line: int(line.replace("partial or older corpus", "").split()[-3])
        self.assertLess(rows(partial), rows(full))

    def test_an_unknown_model_or_a_margin_that_is_not_a_number_is_an_error(self):
        self.assertEqual(cli.main(["compare", "--incumbent", "no-such-model"]), 2)
        self.assertEqual(cli.main(["compare", "--incumbent", "gemini-3.5-flash", "--margin", "nan"]), 2)


if __name__ == "__main__":
    unittest.main()
