"""delivery: is this red check our fault, did the fix work in production, and can this change merge.

WFE-1 finds the cause of a red check. WFE-2 checks a fix against production runs. WFE-3 applies a merge policy.
"""
from . import row, task


def red_check_rule(facts):
    if facts["awaited_result_missing"]:
        return "waiting_gate"
    if facts["cause_in_change"]:
        return "change_caused"
    if facts["failed_outside_tests"]:
        return "test_environment"
    if facts["always_fails_on_main"]:
        return "broken_on_main"
    if facts["same_code_passes_and_fails"]:
        return "flaky_test"
    raise ValueError("the facts do not settle the cause")


def fix_live_rule(facts):
    if facts["running_build_has_active_fix"] is None:
        return "no_evidence"
    if not facts["running_build_has_active_fix"]:
        return "not_deployed"
    if not facts["condition_occurred_again"]:
        return "no_evidence"
    return "not_fixed" if facts["same_failure_again"] else "fixed"


def merge_rule(facts):
    if facts["open_must_fix"] > 0:
        return "blocked_findings"
    if not facts["required_checks_pass_on_head"]:
        return "blocked_checks"
    if facts["valid_approvals"] < facts["approvals_needed"]:
        return "blocked_approval"
    return "ready"


def cause(awaited=False, change=False, outside=False, main=False, mixed=False):
    return {"awaited_result_missing": awaited, "cause_in_change": change, "failed_outside_tests": outside,
            "always_fails_on_main": main, "same_code_passes_and_fails": mixed}


def live(build, condition, failure):
    return {"running_build_has_active_fix": build, "condition_occurred_again": condition, "same_failure_again": failure}


def gate(must_fix, checks, approvals, needed):
    return {"open_must_fix": must_fix, "required_checks_pass_on_head": checks, "valid_approvals": approvals,
            "approvals_needed": needed}


def red_checks():
    task("WFE-1", category="engineering", name="Why is this check red?", ask="What is the cause of this red check?",
         options={"change_caused": "The cause is in something that this pull request adds or edits.",
                  "flaky_test": "The same code passes and fails at different times, and this change is not the cause.",
                  "test_environment": "The runner, the network or a shared service failed before the test code could check anything.",
                  "broken_on_main": "The same check fails each time on main, without this change.",
                  "waiting_gate": "The check waits for a result that is not recorded yet for this commit."},
         shape="classify", input_type="CI check record", expertise="practitioner", rule=red_check_rule)

    aquarium = {
        "check": "unit / python-3.12 · commit b41e90c\n"
                 "FAILED tests/test_manifest.py::test_guest_list_matches_booking\n"
                 "    slot = make_slot(guests=[\"Bo\", \"Ines\", \"Tamar\"])\n"
                 ">   assert build_manifest(slot).names == [\"Bo\", \"Ines\", \"Tamar\"]\n"
                 "E   AssertionError: ['Ines', 'Bo', 'Tamar'] != ['Bo', 'Ines', 'Tamar']\n"
                 "1 failed, 388 passed in 41.20s",
        "attempts_on_b41e90c": "#1 failed (this log)\n#2 passed, 389 of 389\n#3 failed, same test, order was ['Tamar', 'Bo', 'Ines']",
        "pull_request": "Print each guest one time on the tour sheet\n\n"
                        "--- a/tours/manifest.py\n+++ b/tours/manifest.py\n"
                        "@@ def build_manifest(slot):\n"
                        "-    names = [guest.name for guest in slot.guests]\n"
                        "+    names = list({guest.name for guest in slot.guests})\n"
                        "     return Manifest(slot.id, names)\n",
        "thread": "renske-k: attempt 2 was green, so I would just press rerun until it goes through",
    }
    row("WFE-1", "aquarium-guest-set", pair="aquarium", title="Unit check · aquarium tour sheets, guest list",
        facts=cause(change=True, mixed=True), state=aquarium,
        why="The pull request itself turns the guest list into a set, so the order now changes from run to run in the tested function.")
    row("WFE-1", "aquarium-mail-text", pair="aquarium", title="Unit check · aquarium tour sheets, welcome mail",
        facts=cause(mixed=True),
        state=aquarium | {
            "pull_request": "Shorter welcome mail for tour guests\n\n"
                            "--- a/tours/mail.py\n+++ b/tours/mail.py\n"
                            "@@ def welcome(guest):\n"
                            "-    return f\"Dear {guest.name}, we are very happy to see you soon.\"\n"
                            "+    return f\"Hello {guest.name}, see you soon.\"\n\n"
                            "tours/manifest.py on main, last edit 7 months ago:\n"
                            "    names = list({guest.name for guest in slot.guests})\n"
                            "    return Manifest(slot.id, names)\n",
            "thread": "renske-k: both files are in tours/ and the test is about guests, so look at your mail change first"},
        why="The set that changes the order was on main for 7 months, the mail edit is not on the failing path, and the same commit also passed.")

    greenhouse = {
        "failing_step": "pytest climate/ -q\n"
                        "FAILED climate/test_dew_point.py::test_table[t18-rh100]  expected 18.00  got 17.84\n"
                        "FAILED climate/test_dew_point.py::test_table[t24-rh100]  expected 24.00  got 23.83\n"
                        "FAILED climate/test_dew_point.py::test_table[t05-rh100]  expected 5.00   got 4.86\n"
                        "3 failed, 164 passed",
        "diff": "climate/dew_point.py\n"
                " def dew_point(t, rh):\n"
                "+    if rh < 0:\n"
                "+        raise ValueError(f\"humidity {rh}\")\n"
                "     rh = min(rh, 99.0)\n"
                "     gamma = math.log(rh / 100) + A * t / (B + t)\n"
                "     return B * gamma / (A - gamma)\n",
        "nightly_on_main": "Mon  green\n"
                           "Tue  red    climate/test_dew_point.py  3 failed (t18, t24, t05 at rh100; got 17.84, 23.83, 4.86)\n"
                           "Wed  red    climate/test_dew_point.py  3 failed (same rows, same values)",
        "description": "Reject negative humidity from broken probes in the greenhouse. Branch was cut from main on Wednesday at noon.",
    }
    row("WFE-1", "greenhouse-negative-guard", pair="greenhouse", title="Climate tests · greenhouse probes, branch from Wednesday",
        facts=cause(main=True), state=greenhouse,
        why="The limit of 99.0 is an unchanged line in the diff, and main gives the same three wrong values each night since Tuesday.")
    row("WFE-1", "greenhouse-limit-added", pair="greenhouse", title="Climate tests · greenhouse probes, humidity limits",
        facts=cause(change=True),
        state=greenhouse | {
            "diff": "climate/dew_point.py\n"
                    " def dew_point(t, rh):\n"
                    "+    if rh < 0:\n"
                    "+        raise ValueError(f\"humidity {rh}\")\n"
                    "+    rh = min(rh, 99.0)\n"
                    "     gamma = math.log(rh / 100) + A * t / (B + t)\n"
                    "     return B * gamma / (A - gamma)\n",
            "nightly_on_main": "Mon  green\n"
                               "Tue  red    climate/test_export.py  1 failed (csv header has no unit row)\n"
                               "Wed  green  167 passed"},
        why="The diff adds the limit of 99.0, which gives the wrong values at 100 percent; the red night on main was another test.")

    clinic = {
        "pull_request": "Clinic calendar: allow 10-minute vaccine slots\nfiles: slots/rules.py, slots/test_rules.py\nhead: 8c1f07a",
        "checks": "lint              pass   0:31\nunit              pass   4:06   641 tests\nrelease-gate      FAIL  10:04   required",
        "release_gate_log": "13:04:10 head 8c1f07a\n"
                            "13:04:10 read record smoke-suite@8c1f07a ... none\n"
                            "13:09:12 read record smoke-suite@8c1f07a ... none\n"
                            "13:14:14 read record smoke-suite@8c1f07a ... none\n"
                            "13:14:14 stop after 600 s, exit 1\n"
                            "13:14:14 trigger for the next evaluation: smoke-suite.recorded",
        "smoke_suite": "run 5520 · 8c1f07a · started 13:02 · step 7 of 12 · 31 of 58 scenarios done, 31 ok\n"
                       "run 5498 · 77ab310 (parent) · finished 11:40 · 58 of 58 ok",
        "comment": "tilda: the release gate went red right after I changed the slot rules, so the new slots must break the smoke tests",
    }
    row("WFE-1", "clinic-gate-poll", pair="clinic", title="Release gate · clinic calendar, head 8c1f07a at 13:14",
        facts=cause(awaited=True), state=clinic,
        why="The gate found no smoke record for this head and stopped, while the smoke run still works through its scenarios.")
    row("WFE-1", "clinic-banner-fade", pair="clinic", title="Release gate · clinic calendar, head 8c1f07a at 13:31",
        facts=cause(mixed=True),
        state=clinic | {
            "release_gate_log": "13:21:40 head 8c1f07a\n"
                                "13:21:40 read record smoke-suite@8c1f07a ... none\n"
                                "13:26:41 read record smoke-suite@8c1f07a ... found, run 5520, 57 of 58 ok\n"
                                "13:26:41 not ok: reminder_banner_is_gone_after_3s (login page)\n"
                                "13:26:41 exit 1",
            "smoke_suite": "run 5520 · 8c1f07a · finished 13:26 · 57 of 58 ok\n"
                           "single scenario reminder_banner_is_gone_after_3s, repeated by hand:\n"
                           "  8c1f07a             20 times: 18 ok, 2 not ok\n"
                           "  main without the PR 20 times: 17 ok, 3 not ok"},
        why="The record exists; its one failed login-banner scenario passes and fails on both this head and main, away from the slot rules.")

    payroll = {
        "summary_check": "suite-report · commit 30de5b2 · posted 09:47\n"
                         "| job              | conclusion  | cases   |\n"
                         "|------------------|-------------|---------|\n"
                         "| unit             | success     | 902/902 |\n"
                         "| lint             | success     | -       |\n"
                         "| pdf-payslips     | success     | 44/44   |\n"
                         "| statutory-tables | (empty)     | 18/31   |\n"
                         "3 of 4 jobs have a conclusion. State sent: failure. The table is posted again on each job event.",
        "job_statutory_tables": "status: in_progress, started 09:21\n"
                                "usual duration on main: 40 to 45 min\n"
                                "09:46:58 case 18 holiday-pay-leap-year ok\n"
                                "09:47:20 case 19 overtime-night-shift running",
        "change": "Payroll export: new column for the night shift bonus (export/columns.py, +38 -4)",
        "chat": "omari: suite-report is red, 18/31 on the statutory tables means 13 broken cases from the bonus column",
    }
    row("WFE-1", "payroll-table-partial", pair="payroll", title="Test summary · payroll export, posted 09:47",
        facts=cause(awaited=True), state=payroll,
        why="The statutory job is at case 19 with no failed case, and the summary counts a job without a conclusion as a failure.")
    row("WFE-1", "payroll-host-lost", pair="payroll", title="Test summary · payroll export, posted 09:33",
        facts=cause(outside=True),
        state=payroll | {
            "summary_check": "suite-report · commit 30de5b2 · posted 09:33\n"
                             "| job              | conclusion  | cases   |\n"
                             "|------------------|-------------|---------|\n"
                             "| unit             | success     | 902/902 |\n"
                             "| lint             | success     | -       |\n"
                             "| pdf-payslips     | success     | 44/44   |\n"
                             "| statutory-tables | failure     | 0/31    |\n"
                             "4 of 4 jobs have a conclusion. State sent: failure. The table is posted again on each job event.",
            "job_statutory_tables": "status: completed, started 09:21, ended 09:32\n"
                                    "usual duration on main: 40 to 45 min\n"
                                    "09:21:40 Set up job: pull base image layer 3 of 9\n"
                                    "09:32:01 no heartbeat from host pool-b-07 for 600 s, job closed by the scheduler",
            "chat": "omari: suite-report is red, 0/31 on the statutory tables means that the bonus column broke all cases"},
        why="The host stopped during the image pull, so no statutory case started, and all jobs have a conclusion.")

    caves = {
        "red_check": "game-tests / linux\n"
                     "test_exit_is_reachable (levels.test_caves)\n"
                     "  seed = int(time.time())  ->  1764061213\n"
                     "  level = build_cave(seed)\n"
                     "  AssertionError: no path from spawn (2, 9) to exit (61, 4)\n"
                     "Ran 517 tests, failures=1",
        "history_of_this_test": "this pull request, commit e07d: attempt 1 F, attempt 2 .\n"
                                "main, last 14 runs, old to new:  . . F . . . . . F . . . . .",
        "files_changed": "levels/names.py        | 12 ++++++------\nassets/fonts/title.fnt |  1 +",
        "review_note": "The author renames six cave levels. Reviewer: 'you are inside levels/, and a levels test is red, please check your part.'",
    }
    row("WFE-1", "caves-names-e07d", pair="caves", title="Game tests · cave level names, commit e07d",
        facts=cause(mixed=True), state=caves,
        why="The test uses the clock as its seed; the same commit passed on attempt 2, and main shows single failures between passes.")
    row("WFE-1", "caves-names-e19b", pair="caves", title="Game tests · cave level names, commit e19b",
        facts=cause(main=True),
        state=caves | {
            "history_of_this_test": "this pull request, commit e19b: attempt 1 F, attempt 2 F\n"
                                    "main, last 14 runs, old to new:  . . . . . . F F F F F F F F\n"
                                    "first F on main: merge 'caves: wider lava pools'"},
        why="Main fails this test on each of its last eight runs since the lava merge, and this change only renames levels.")

    museum = {
        "job": "audio-guide / package\n"
               "[prepare] checkout 0b7c2e4\n"
               "[prepare] free space on /: 14.2 GB\n"
               "[encode ] tour_en.wav -> tour_en.ogg\n"
               "[encode ] tour_ja.wav -> tour_ja.ogg\n"
               "[encode ] write error: No space left on device\n"
               "exit status 28",
        "disk_report_at_exit": "61.0G  /var/lib/builder/layers   (written by 9 earlier jobs, 2 to 5 days old)\n"
                               " 1.9G  /work/audio-guide\n"
                               "14.1G  /var/lib/builder/tmp      (owner: job 7710, image export of another project, active)\n"
                               "   0B  free",
        "change": "Audio guide: add Japanese tour\n+ audio/tour_ja.wav (310 MB)\n+ tours.yaml, 4 lines",
        "other_runs": "main, yesterday, host pack-02: ok, work folder at exit 1.6G\nthis run: host pack-05",
    }
    row("WFE-1", "museum-shared-host", pair="museum", title="Package job · museum audio guide, host pack-05",
        facts=cause(outside=True), state=museum,
        why="The work folder used only 1.9 GB; old layers and another project's export filled the shared host.")
    row("WFE-1", "museum-raw-takes", pair="museum", title="Package job · museum audio guide, Japanese tour",
        facts=cause(change=True),
        state=museum | {
            "disk_report_at_exit": "61.1G  /var/lib/builder/layers   (same as yesterday)\n"
                                   "15.8G  /work/audio-guide\n"
                                   "       of this 13.9G  /work/audio-guide/build/takes\n"
                                   " 0.2G  /var/lib/builder/tmp\n"
                                   "   0B  free",
            "change": "Audio guide: add Japanese tour\n+ audio/tour_ja.wav (310 MB)\n+ tours.yaml, 4 lines\n"
                      "~ encode.sh:  + split_takes --keep-raw --out build/takes \"$f\"",
            "other_runs": "main, yesterday, host pack-05: ok, work folder at exit 1.6G\nthis run: host pack-05"},
        why="The new --keep-raw step in this change wrote 13.9 GB of takes; main uses 1.6 GB on the same host.")

    seeds = {
        "check_output": "bundle-budget\n"
                        "  entry             size      limit\n"
                        "  shop.js           241.3 kB  240.0 kB   over by 1.3 kB\n"
                        "  admin.js          118.0 kB  150.0 kB   ok\n"
                        "Budget exceeded. See the budget file for the owner of each entry.",
        "size_history": "commit    branch              shop.js    bundle-budget\n"
                        "a90c1f2   main (merge base)   238.8 kB   ok\n"
                        "44e7d10   this pull request   241.3 kB   red\n"
                        "51bb6c3   main (newest)       238.9 kB   ok",
        "diffstat": "shop/basket/GiftNote.tsx   | 57 +++++\nshop/basket/index.ts       |  1 +\n2 files changed",
        "author": "I only add a small gift note to the seed packet basket, 57 lines. This budget was always tight. I did not touch the build setup.",
    }
    row("WFE-1", "seeds-gift-note", pair="seeds", title="Bundle size check · seed shop basket, commit 44e7d10",
        facts=cause(change=True), state=seeds,
        why="Main stays below the limit at the merge base and now; the entry grew by 2.5 kB only on this pull request.")
    row("WFE-1", "seeds-help-text", pair="seeds", title="Bundle size check · seed shop basket, commit 9d02ab8",
        facts=cause(main=True),
        state=seeds | {
            "size_history": "commit    branch              shop.js    bundle-budget\n"
                            "a90c1f2   main                238.8 kB   ok\n"
                            "c3310be   main (merge base)   241.3 kB   red\n"
                            "9d02ab8   this pull request   241.3 kB   red\n"
                            "51bb6c3   main (newest)       241.4 kB   red",
            "diffstat": "server/orders/gift_note.py | 57 +++++\nserver/orders/__init__.py  |  1 +\n2 files changed",
            "author": "I add a small gift note to the seed packet orders, 57 lines. The check was ok when I looked at a90c1f2 this morning."},
        why="The size was already 241.3 kB and red at the merge base, and this change edits only server files.")

    balloon = {
        "report": "telemetry-it · commit 6f2d\n"
                  "tests/it/test_downlink.py::test_all_frames_arrive ERROR\n"
                  "  at setup: fixture broker_session (conftest.py:22)\n"
                  "  ConnectionRefusedError: broker.ci.example:5671\n"
                  "0 passed, 0 failed, 1 error, 11 not started",
        "test_source": "def test_all_frames_arrive(broker_session):\n"
                       "    send_frames(broker_session, count=50)\n"
                       "    time.sleep(0.2)\n"
                       "    assert len(received(broker_session)) == 50",
        "shared_broker_events": "14:02:11 stop requested by host patch job\n14:08:47 listening on 5671\n(this check ran at 14:05:30)",
        "second_run": "commit 6f2d, 14:40: 12 passed",
        "about_the_change": "Adds a unit label to the altitude plot on the weather balloon page (web/plot.js). "
                            "Mail from the tester: 'It passes the second time, so this is that badly written sleep in the test again.'",
    }
    row("WFE-1", "balloon-setup-1405", pair="balloon", title="Integration tests · weather balloon downlink, 14:05 run",
        facts=cause(outside=True), state=balloon,
        why="The shared broker was down for a host patch, and the error came in the fixture before the test sent a frame.")
    row("WFE-1", "balloon-frames-1621", pair="balloon", title="Integration tests · weather balloon downlink, 16:21 run",
        facts=cause(mixed=True),
        state=balloon | {
            "report": "telemetry-it · commit 6f2d\n"
                      "tests/it/test_downlink.py::test_all_frames_arrive FAILED\n"
                      "  tests/it/test_downlink.py:14\n"
                      "  assert 49 == 50\n"
                      "11 passed, 1 failed, 0 errors",
            "shared_broker_events": "14:02:11 stop requested by host patch job\n14:08:47 listening on 5671\n"
                                    "16:21:03 session it-6f2d open, 50 in, 50 out, last out after 0.23 s\n(this check ran at 16:21:00)",
            "second_run": "commit 6f2d, 16:40: 12 passed",
            "about_the_change": "Adds a unit label to the altitude plot on the weather balloon page (web/plot.js). "
                                "Mail from the tester: 'The broker was down today, so this is the broker again.'"},
        why="The broker delivered all 50 frames, but the last came after the fixed 0.2 s sleep; the same commit passed later.")

    auction = {
        "error": "live-lots / test_summary_during_bids\n"
                 "  File \"auction/summary.py\", line 31, in totals\n"
                 "    for lot_id, bids in LIVE.items():\n"
                 "RuntimeError: dictionary changed size during iteration",
        "diff": "auction/live.py\n"
                " LIVE = {}\n"
                "+def prune_closed(every=0.05):\n"
                "+    while True:\n"
                "+        for lot_id in [k for k, v in LIVE.items() if v.closed]:\n"
                "+            LIVE.pop(lot_id, None)\n"
                "+        time.sleep(every)\n"
                "+\n"
                "+threading.Thread(target=prune_closed, daemon=True).start()\n",
        "repeat_job": "same test in a loop, same machine type\n"
                      "  merge base 1d4f   200 runs     0 red\n"
                      "  this head  7ac2    40 runs    11 red",
        "bot_comment": "This test had different results on the same commit. Label suggested: unstable-test. Rerun started.",
    }
    row("WFE-1", "auction-loop-7ac2", pair="auction", title="Live lots test · auction site, head 7ac2",
        facts=cause(change=True, mixed=True), state=auction,
        why="The merge base never fails in 200 runs; the new thread removes entries from the dictionary while the summary reads it.")
    row("WFE-1", "auction-loop-7be8", pair="auction", title="Live lots test · auction site, head 7be8",
        facts=cause(mixed=True),
        state=auction | {
            "diff": "auction/live.py\n"
                    " LIVE = {}\n"
                    " def prune_closed(every=0.05):\n"
                    "     while True:\n"
                    "         for lot_id in [k for k, v in LIVE.items() if v.closed]:\n"
                    "             LIVE.pop(lot_id, None)\n"
                    "         time.sleep(every)\n"
                    " \n"
                    " threading.Thread(target=prune_closed, daemon=True).start()\n"
                    "+\n"
                    "+def lot_title(lot):\n"
                    "+    return lot.name.strip() or f\"Lot {lot.id}\"\n",
            "repeat_job": "same test in a loop, same machine type\n"
                          "  merge base 1d4f   200 runs    57 red\n"
                          "  this head  7be8    40 runs    11 red",
            "bot_comment": "This pull request edits auction/live.py, which is in the stack of the red test. Label suggested: regression."},
        why="The merge base is red in 57 of 200 runs, the same rate as this head, and the change only adds a function for the title of a lot.")

    bank = {
        "check_log": "statement-api / contract\n"
                     "collected 26 items\n"
                     "session fixture: POST sandbox.ledger.example/login -> 503 (retry 1)\n"
                     "session fixture: POST sandbox.ledger.example/login -> 503 (retry 2)\n"
                     "session fixture: POST sandbox.ledger.example/login -> 503 (retry 3)\n"
                     "26 errors at setup, 0 tests called",
        "main_branch": "Thu 10:10  26 errors at setup, sandbox login 503\n"
                       "Thu 09:10  26 errors at setup, sandbox login 503\n"
                       "Wed 17:10  26 passed",
        "pull_request": "Statement PDF: print the card fee on its own line. Edits: pdf/lines.py, fees/table.py. Opened Thu 10:22.",
        "sandbox_page": "Sandbox ledger, used by six teams. Thu: restore from backup, login is closed from 08:30, end not known.",
    }
    row("WFE-1", "bank-contract-morning", pair="bank", title="Contract tests · bank statement service, Thursday 10:22",
        facts=cause(outside=True, main=True), state=bank,
        why="The shared sandbox refused the login, so no test was called; main is red for the same outage and not for a defect in main.")
    row("WFE-1", "bank-contract-afternoon", pair="bank", title="Contract tests · bank statement service, Thursday 15:40",
        facts=cause(main=True),
        state=bank | {
            "check_log": "statement-api / contract\n"
                         "collected 26 items\n"
                         "session fixture: POST sandbox.ledger.example/login -> 503 (retry 1)\n"
                         "session fixture: POST sandbox.ledger.example/login -> 200\n"
                         "test_monthly_fee_total: expected 1.50, answer was 1.75\n"
                         "25 passed, 1 failed",
            "main_branch": "Thu 15:10  25 passed, 1 failed: test_monthly_fee_total 1.75\n"
                           "Thu 14:10  25 passed, 1 failed: test_monthly_fee_total 1.75\n"
                           "Thu 13:25  merged: 'new fee table for next year'\n"
                           "Thu 13:10  26 passed",
            "pull_request": "Statement PDF: print the card fee on its own line. Edits: pdf/lines.py, pdf/test_lines.py. Opened Thu 15:40.",
            "sandbox_page": "Sandbox ledger, used by six teams. Thu: restore from backup, login was closed from 08:30 to 12:15."},
        why="The login worked on retry and the test ran; main gives the same 1.75 on each run since the fee table merge.")

    subtitles = {
        "check": "render-arm · queued today 08:10 · cancelled after 60 min\n"
                 "annotation: no runner took this job. Requested labels: [self-hosted, arm-xl]",
        "runner_fleet": "name       labels                  state\n"
                        "arm-1      self-hosted, arm-xl     offline, last seen 05:52\n"
                        "arm-2      self-hosted, arm-xl     offline, last seen 05:52\n"
                        "arm-3      self-hosted, arm-xl     offline, last seen 05:53\n"
                        "x86-1      self-hosted, x86-l      idle\n"
                        "x86-2      self-hosted, x86-l      busy",
        "changed_files": ".ci/render.yml\n"
                         "   render-arm:\n"
                         "     runs-on: [self-hosted, arm-xl]\n"
                         "-    timeout: 45\n"
                         "+    timeout: 60\n"
                         "subtitles/wrap.py  | 20 ++++----",
        "last_main_run": "yesterday 21:30, render-arm passed in 38 min on arm-2",
        "remark": "Editor of the film subtitle tool: 'You changed the workflow file and now the job does not start. That is not a coincidence.'",
    }
    row("WFE-1", "subtitles-timeout-edit", pair="subtitles", title="Render job · film subtitle tool, timeout edit",
        facts=cause(outside=True), state=subtitles,
        why="The label is unchanged and all three machines with this label went offline before the job; the timeout edit cannot stop the start.")
    row("WFE-1", "subtitles-label-edit", pair="subtitles", title="Render job · film subtitle tool, workflow edit",
        facts=cause(change=True),
        state=subtitles | {
            "check": "render-arm · queued today 08:10 · cancelled after 60 min\n"
                     "annotation: no runner took this job. Requested labels: [self-hosted, arm-l]",
            "runner_fleet": "name       labels                  state\n"
                            "arm-1      self-hosted, arm-xl     idle\n"
                            "arm-2      self-hosted, arm-xl     idle\n"
                            "arm-3      self-hosted, arm-xl     offline, last seen 05:53\n"
                            "x86-1      self-hosted, x86-l      idle\n"
                            "x86-2      self-hosted, x86-l      busy",
            "changed_files": ".ci/render.yml\n"
                             "   render-arm:\n"
                             "-    runs-on: [self-hosted, arm-xl]\n"
                             "+    runs-on: [self-hosted, arm-l]\n"
                             "     timeout: 60\n"
                             "subtitles/wrap.py  | 20 ++++----",
            "remark": "Editor of the film subtitle tool: 'arm-3 is offline since this morning, so tell the machine team and wait.'"},
        why="The change asks for the label arm-l, which no machine has; two arm-xl machines are idle.")

    reader = {
        "status": {"context": "cold-start-budget", "state": "failure", "sha": "d2207fa", "time": "09:55",
                   "text": "2 of 3 regions within 700 ms"},
        "status_script_output": "need: north, south, islands\n"
                                "north    612 ms   ok\n"
                                "south    655 ms   ok\n"
                                "islands  -        probe job 311 started 09:41, usual time 35 min\n"
                                "write state=failure (rule: each region needs a value within 700 ms)\n"
                                "subscribed to: probe.finished",
        "main_reference": "islands on main, last 4 nights, oldest first: 684, 679, 690, 681 ms",
        "pull_request": "News reader app: load the crossword only when the reader opens it. "
                        "Reviewer: 'The islands were always the slow region. I think that your lazy load pushed them over 700.'",
    }
    row("WFE-1", "reader-islands-0955", pair="reader", title="Cold start budget · news reader app, status of 09:55",
        facts=cause(awaited=True), state=reader,
        why="The islands value does not exist yet, because probe 311 is still in its usual run time; the other regions are in the limit.")
    row("WFE-1", "reader-islands-1018", pair="reader", title="Cold start budget · news reader app, status of 10:18",
        facts=cause(main=True),
        state=reader | {
            "status": {"context": "cold-start-budget", "state": "failure", "sha": "d2207fa", "time": "10:18",
                       "text": "2 of 3 regions within 700 ms"},
            "status_script_output": "need: north, south, islands\n"
                                    "north    612 ms   ok\n"
                                    "south    655 ms   ok\n"
                                    "islands  811 ms   over   probe job 311 finished 10:17\n"
                                    "write state=failure (rule: each region needs a value within 700 ms)\n"
                                    "subscribed to: probe.finished",
            "main_reference": "islands on main, last 4 nights, oldest first: 684, 818, 815, 820 ms (state: ok, failure, failure, failure)\n"
                              "probe on the merge base of this pull request, today 08:10: 816 ms, failure"},
        why="The islands value is recorded, and the merge base and three nights on main are over the limit by the same amount.")

    checkout = {
        "gate": "language-gate: FAILED on head 5e81\n"
                "  results/5e81/strings.json   not found\n"
                "  results/40cf/strings.json   found: fail, 3 keys without a German text\n"
                "  gate needs a result for the head. Exit 1.",
        "jobs_for_5e81": "strings-scan   running   started 2 min ago   (median 6 min)\n"
                         "language-gate  failed    started 2 min ago   runs again after strings-scan",
        "commits": "5e81  add German text for delivery hints (3 keys)\n40cf  add delivery hints to the furniture checkout",
        "locale_diff_against_main": "en.json  + hint.stairs, + hint.lift, + hint.parking\nde.json  + hint.stairs, + hint.lift, + hint.parking",
        "team_note": "piotr-m: it still says 3 keys without a German text, your second commit did not help",
    }
    row("WFE-1", "checkout-hints-second-push", pair="checkout", title="Language gate · furniture checkout, second push",
        facts=cause(awaited=True), state=checkout,
        why="The failure with 3 keys belongs to the older commit 40cf; the scan for head 5e81 still runs, and the texts are now there.")
    row("WFE-1", "checkout-hints-typo", pair="checkout", title="Language gate · furniture checkout, delivery hints",
        facts=cause(change=True),
        state=checkout | {
            "gate": "language-gate: FAILED on head 5e81\n"
                    "  results/5e81/strings.json   found: fail, 1 key without a German text\n"
                    "  results/40cf/strings.json   found: fail, 3 keys without a German text\n"
                    "  the result for the head is not ok. Exit 1.",
            "jobs_for_5e81": "strings-scan   done      6 min\n"
                             "language-gate  failed    started 1 min ago",
            "locale_diff_against_main": "en.json  + hint.stairs, + hint.lift, + hint.parking\nde.json  + hint.stairs, + hint.lift, + hint.parkng",
            "team_note": "piotr-m: that gate always looks at the old commit first, give it some minutes"},
        why="The scan result for the head exists, and this change adds the German key as hint.parkng instead of hint.parking.")


def fixes():
    task("WFE-2", category="engineering", name="Did the fix work in production?", ask="Did this fix work in production?",
         options={"fixed": "The build with the fix met the same condition in production, and the failure did not come back.",
                  "not_fixed": "The build with the fix met the same condition in production, and the same failure came back.",
                  "not_deployed": "The later production work ran on a build without the fix, or with the fix switched off.",
                  "no_evidence": "The build is not known, or the condition did not occur in production on a build with the fix."},
         shape="verify", input_type="deploy and run record", expertise="practitioner", rule=fix_live_rule, abstain="no_evidence")

    labels = {
        "ticket": "Parcel labels: the print job stops with `glyph not in font` when a street or city has a letter outside basic Latin "
                  "(first seen with Łódź). Fix: commit 7f3a, fallback font.",
        "release": "label-printer 5.8.1 = 5.8.0 + 7f3a + b002 (log format)\ndeployed Tue 18:00 to all depots",
        "print_run": "Wed 06:00 label-printer 5.8.1 depot north\n"
                     "input rows 1,204\n"
                     "charset scan: basic 1,204, extended 0\n"
                     "labels printed 1,204, stopped 0\n"
                     "finished OK in 212 s",
        "reply": "depot lead: first full green morning in two weeks, thank you!",
    }
    row("WFE-2", "labels-wednesday", pair="labels", title="Parcel label printing · Wednesday run at depot north",
        facts=live(True, False, False), state=labels,
        why="The run used the build with the fix, but the scan shows zero addresses with extended letters.")
    row("WFE-2", "labels-thursday", pair="labels", title="Parcel label printing · Thursday run at depot north",
        facts=live(True, True, False),
        state=labels | {
            "print_run": "Thu 06:00 label-printer 5.8.1 depot north\n"
                         "input rows 1,187\n"
                         "charset scan: basic 1,169, extended 18\n"
                         "labels printed 1,187, stopped 0\n"
                         "printer 4: paper low (warning)\n"
                         "finished WITH WARNINGS in 220 s",
            "reply": "depot lead: there is a warning on the run again, is that the same thing?"},
        why="Build 5.8.1 holds the fix, and it printed all 18 labels with extended letters; the paper warning is another matter.")

    buses = {
        "problem": "School bus planner: when two planners save the same route within one second, one stop is sometimes stored twice. "
                   "Fix is change 881, a version check on save.",
        "deploy_log": "Nov 03 07:10  planner 11.3 live   (881, 884, 886)\n"
                      "Nov 03 09:45  planner 11.2 live   reason: login page slow after 11.3\n"
                      "Nov 05 08:00  config only: map tiles key",
        "save_audit": "Nov 06, all schools\n"
                      "saves 2,310\n"
                      "saves of one route by two planners less than 1 s apart: 9 pairs\n"
                      "routes with a stop stored twice at end of day: 0",
        "status_page": "Change 881: released on Nov 03. Tracker state: Done.",
    }
    row("WFE-2", "buses-audit-nov06", pair="buses", title="School bus planner · save audit of Nov 06",
        facts=live(False, True, False), state=buses,
        why="Release 11.3 with change 881 was replaced by 11.2 after some hours, so the audit of Nov 06 ran on a build without it.")
    row("WFE-2", "buses-audit-nov07", pair="buses", title="School bus planner · save audit of Nov 07",
        facts=live(True, True, False),
        state=buses | {
            "deploy_log": "Nov 03 07:10  planner 11.3 live   (881, 884, 886)\n"
                          "Nov 03 09:45  planner 11.2 live   reason: login page slow after 11.3\n"
                          "Nov 06 19:30  planner 11.4 live   (881, 884, 886, 890 login cache)",
            "save_audit": "Nov 07, all schools\n"
                          "saves 2,275\n"
                          "saves of one route by two planners less than 1 s apart: 7 pairs\n"
                          "routes with a stop stored twice at end of day: 0"},
        why="Release 11.4 brought change 881 back before Nov 07, and seven close save pairs left no double stop.")

    pharmacy = {
        "incident": "Night stock count fails for pharmacies with more than 50,000 lines: `cursor timeout at 900 s`. "
                    "Fix: PR 412, read the count in pages. Merged Dec 01, in release 2.19.",
        "release_board": "component       before   now    changed\n"
                         "stock-api       2.18     2.19   Dec 02 12:04\n"
                         "stock-web       2.18     2.19   Dec 02 12:04\n"
                         "stock-worker    2.18     2.19   Dec 02 12:05",
        "worker_log": "Dec 03 01:00:02 stock-worker image=sha-c71e release=2.19\n"
                      "Dec 03 01:00:02 pharmacy 0077, 63,410 lines\n"
                      "Dec 03 01:15:03 ERROR cursor timeout at 900 s\n"
                      "Dec 02 01:00:01 stock-worker image=sha-90aa release=2.18\n"
                      "Dec 02 01:15:02 ERROR cursor timeout at 900 s",
        "where_the_count_runs": "The API only queues the count. The worker reads the lines and holds the cursor.",
    }
    row("WFE-2", "pharmacy-dec03-c71e", pair="pharmacy", title="Pharmacy stock count · night of Dec 03, pharmacy 0077",
        facts=live(True, True, True), state=pharmacy,
        why="The worker ran release 2.19 on a new image with 63,410 lines and stopped with the same cursor timeout.")
    row("WFE-2", "pharmacy-dec03-90aa", pair="pharmacy", title="Pharmacy stock count · night of Dec 03, release board",
        facts=live(False, True, True),
        state=pharmacy | {
            "release_board": "component       before   now    changed\n"
                             "stock-api       2.18     2.19   Dec 02 12:04\n"
                             "stock-web       2.18     2.19   Dec 02 12:04\n"
                             "stock-worker    2.18     2.19   Dec 02 12:05 (requested)",
            "worker_log": "Dec 03 01:00:02 stock-worker image=sha-90aa release=2.18\n"
                          "Dec 03 01:00:02 pharmacy 0077, 63,410 lines\n"
                          "Dec 03 01:15:03 ERROR cursor timeout at 900 s\n"
                          "Dec 02 01:00:01 stock-worker image=sha-90aa release=2.18\n"
                          "Dec 02 01:15:02 ERROR cursor timeout at 900 s"},
        why="The worker that holds the cursor still ran image sha-90aa of release 2.18 on Dec 03.")

    captions = {
        "bug": "Live captions: if a sound packet arrives after its segment is closed, the caption line for it is lost. "
               "Patch 'late-merge' keeps the segment open for 400 ms.",
        "player_build": "caption-server 0.44.2, commit list: late-merge, metrics-names, bump-codec. In production since Friday.",
        "metrics_since_friday": {"streams": 326, "segments_closed": 91877, "packets_after_close": 0, "caption_lines_lost": 0,
                                 "server_errors": 0},
        "metrics_week_before": {"streams": 341, "segments_closed": 95020, "packets_after_close": 212, "caption_lines_lost": 212,
                                "server_errors": 3},
        "note": "`packets_after_close` counts what the network delivers late. The counter compares with the first end time of a segment, before the patch code. "
                "Post in the media channel: 'From 212 lost lines to 0. That is what I call a patch.'",
    }
    row("WFE-2", "captions-326-streams", pair="captions", title="Live captions · counters since Friday, 326 streams",
        facts=live(True, False, False), state=captions,
        why="No packet arrived after a segment was closed since Friday, so the patch had nothing to repair.")
    row("WFE-2", "captions-333-streams", pair="captions", title="Live captions · counters since Friday, 333 streams",
        facts=live(True, True, True),
        state=captions | {
            "metrics_since_friday": {"streams": 333, "segments_closed": 93104, "packets_after_close": 188, "caption_lines_lost": 41,
                                     "server_errors": 0},
            "note": "`packets_after_close` counts what the network delivers late. The counter compares with the first end time of a segment, before the patch code. "
                    "Post in the media channel: 'From 212 lost lines to 41, and no server errors. That is what I call a patch.'"},
        why="188 late packets arrived on the patched build, and 41 of them still lost their caption line.")

    invoices = {
        "defect": "Invoice totals in currencies with three decimals (KWD, BHD) differ from the ledger by 0.005. Fixed in build 1190: "
                  "round to the decimals of the currency.",
        "job": "invoice-close, Monday, build 1193 (1190 is an ancestor)\nstatus: FAILED",
        "steps": "1 collect        ok     8,112 invoices\n"
                 "2 total          ok     KWD 41, BHD 6, other 8,065\n"
                 "3 compare        ok     differences: 0\n"
                 "4 send to bank   error  sftp: password expired for user close-bot",
        "earlier": "invoice-close, last Monday, build 1187\nstatus: SUCCEEDED\ncompare: differences: 5 (KWD 4, BHD 1), each 0.005",
    }
    row("WFE-2", "invoices-build-1193", pair="invoices", title="Invoice close · Monday job, build 1193",
        facts=live(True, True, False), state=invoices,
        why="On a build with the fix, 47 three-decimal invoices gave no difference; the expired password is a different failure.")
    row("WFE-2", "invoices-build-1194", pair="invoices", title="Invoice close · Monday job, build 1194",
        facts=live(True, True, True),
        state=invoices | {
            "job": "invoice-close, Monday, build 1194 (1190 is an ancestor)\nstatus: SUCCEEDED",
            "steps": "1 collect        ok     8,240 invoices\n"
                     "2 total          ok     KWD 39, BHD 8, other 8,193\n"
                     "3 compare        ok     differences: 2 (BHD 2), each 0.005, below the stop limit of 10\n"
                     "4 send to bank   ok     1 file"},
        why="The job is green, but two BHD invoices still differ by 0.005 on a build that holds the fix.")

    hotel = {
        "summary": "Hotel door service. Each Sunday at 03:00 the master key is rotated. After the rotation, doors on floors with a repeater "
                   "refused guest cards until a restart. Fix: version 8.0.3 sends the new key to repeaters too.",
        "timeline": "Sun 14  03:00 rotation, 8.0.2, 37 doors refuse cards, restart 05:20\n"
                    "Mon 15  11:00 version 8.0.3 on all controllers\n"
                    "Tue 16  1,911 door openings, 0 refused\n"
                    "Wed 17  1,874 door openings, 0 refused\n"
                    "Thu 18  1,902 door openings, 0 refused  <- today",
        "controller": "GET /version -> 8.0.3, uptime 3 d 1 h",
        "manager": "Three days without one refused card, also on the repeater floors. Can we tell the front desk that it is solved?",
    }
    row("WFE-2", "hotel-thursday-18", pair="hotel", title="Hotel door service · state on Thursday 18",
        facts=live(True, False, False), state=hotel,
        why="Version 8.0.3 runs, but no Sunday key rotation occurred after the deploy, and the rotation is the condition.")
    row("WFE-2", "hotel-monday-22", pair="hotel", title="Hotel door service · state on Monday 22",
        facts=live(True, True, False),
        state=hotel | {
            "timeline": "Sun 14  03:00 rotation, 8.0.2, 37 doors refuse cards, restart 05:20\n"
                        "Mon 15  11:00 version 8.0.3 on all controllers\n"
                        "Sat 20  2,204 door openings, 0 refused\n"
                        "Sun 21  03:00 rotation, 2,051 door openings, 3 refused (cards past check-out)\n"
                        "Mon 22  1,866 door openings, 0 refused  <- today",
            "controller": "GET /version -> 8.0.3, uptime 7 d 1 h",
            "manager": "I still see refused cards on Sunday after the rotation. Did this really help?"},
        why="The Sunday rotation occurred on 8.0.3 without a restart, and the three refused cards were past check-out.")

    clinic = {
        "failure": "Reminder texts go out one hour early for appointments after the clock change. Fix commit: d94c1b0 'use clinic time zone'.",
        "git": "$ git log --oneline v3.13.0..v3.14.0\n"
               "a01f77e bump sms client\n"
               "6bd2e05 admin: export opt-outs\n"
               "$ git log --oneline v3.14.0..main\n"
               "d94c1b0 use clinic time zone\n"
               "19e0c4d docs: on-call page",
        "production": "reminder-service v3.14.0, rolled out Mar 28 16:00, 4 of 4 instances",
        "after": "Mar 30 (first day after the clock change): 212 reminders sent, 212 one hour early.\n"
                 "Developer: 'I merged this on Mar 28 at 17:10 and there was a release on the same day. So the idea of the fix is wrong.'",
    }
    row("WFE-2", "clinic-mar30-early", pair="clinic-reminders", title="Clinic reminder texts · Mar 30, release of Mar 28",
        facts=live(False, True, True), state=clinic,
        why="The fix commit is after the tag v3.14.0 in the log, and production runs v3.14.0.")
    row("WFE-2", "clinic-mar30-partly", pair="clinic-reminders", title="Clinic reminder texts · Mar 30, four instances",
        facts=live(True, True, True),
        state=clinic | {
            "git": "$ git log --oneline v3.13.0..v3.14.0\n"
                   "d94c1b0 use clinic time zone\n"
                   "a01f77e bump sms client\n"
                   "6bd2e05 admin: export opt-outs\n"
                   "$ git log --oneline v3.14.0..main\n"
                   "19e0c4d docs: on-call page",
            "after": "Mar 30 (first day after the clock change): 212 reminders sent, 60 one hour early, all from the weekly batch (cron inside reminder-service), batch log: `Mar 29 20:00 v3.14.0 send_at zone=server`.\n"
                     "Developer: 'I merged this on Mar 28 at 15:10. Those 60 must come from an old release.'"},
        why="The tag v3.14.0 holds the commit and runs on all instances, but 60 reminders after the clock change were still early.")

    concert = {
        "issue": "Two buyers can get the same seat when they press Pay at the same moment. Repair: seat lock, merged as part of tickets 40.",
        "release_check": "GET /healthz\n{\"service\": \"tickets\", \"release\": 40, \"commit\": \"ee17\", \"started\": \"Sat 09:00\"}",
        "settings_dump": "seat_lock.enabled = false      # default in release 40\n"
                         "seat_lock.ttl_s   = 20\n"
                         "queue.max_wait_s  = 300\n"
                         "changed since start: none",
        "saturday_sale": "hall: harbour stage, 1,850 seats, sold out in 11 min\n"
                         "same seat, two Pay calls less than 100 ms apart: 6\n"
                         "seats sold two times: 0",
        "message": "Box office: 'Release 40 is live and we sold no seat two times on Saturday. Close the issue?'",
    }
    row("WFE-2", "concert-harbour-default", pair="concert", title="Concert seat sales · Saturday, harbour stage, 1,850 seats",
        facts=live(False, True, False), state=concert,
        why="Release 40 runs with seat_lock.enabled = false and no later change, so the repair was not active in the sale.")
    row("WFE-2", "concert-harbour-override", pair="concert", title="Concert seat sales · Saturday, harbour stage, settings dump",
        facts=live(True, True, False),
        state=concert | {
            "settings_dump": "seat_lock.enabled = true       # default in release 40: false, set by ops Sat 09:12, active at once\n"
                             "seat_lock.ttl_s   = 20\n"
                             "queue.max_wait_s  = 300\n"
                             "sale opened: Sat 10:00",
            "message": "Box office: 'I read that the lock is off by default in release 40, so Saturday tells us nothing, right?'"},
        why="Operations switched the lock on before the sale, and six close double payments gave no seat sold two times.")

    league = {
        "report": "At the season change, players with equal points lose their rank and show as 0. "
                  "The correction is 'rank: stable order for equal points' (#2207).",
        "changelog_live_version": "## 9.6.0 (live since Oct 28)\n"
                                  "- rank: stable order for equal points (#2207)\n"
                                  "- shop: winter skins (#2211)\n"
                                  "- Revert \"rank: stable order for equal points\" (#2219)\n"
                                  "- chat: longer names (#2220)",
        "season_change": "Nov 01 00:00, server version 9.6.0\n"
                         "players ranked: 48,210\n"
                         "players with equal points: 3,902\n"
                         "players with rank 0: 3,377",
        "forum": "Moderator: 'The patch notes of 9.6.0 say that this is corrected. It is clearly not.'",
    }
    row("WFE-2", "league-changelog-2219", pair="league", title="Game league ranks · season change of Nov 01",
        facts=live(False, True, True), state=league,
        why="Version 9.6.0 also holds the revert #2219, so the correction is not in the code that did the season change.")
    row("WFE-2", "league-changelog-2224", pair="league", title="Game league ranks · season change of Nov 01, version 9.6.1",
        facts=live(True, True, False),
        state=league | {
            "changelog_live_version": "## 9.6.1 (live since Oct 30)\n"
                                      "- Reapply \"rank: stable order for equal points\" (#2224)\n"
                                      "## 9.6.0 (Oct 28)\n"
                                      "- rank: stable order for equal points (#2207)\n"
                                      "- shop: winter skins (#2211)\n"
                                      "- Revert \"rank: stable order for equal points\" (#2219)",
            "season_change": "Nov 01 00:00, server version 9.6.1\n"
                             "players ranked: 48,466\n"
                             "players with equal points: 3,871\n"
                             "players with rank 0: 0",
            "forum": "Moderator: 'I see a revert of the rank patch in the notes. So we got lucky this season.'"},
        why="Version 9.6.1 applied the correction again, and 3,871 players with equal points kept a rank at the season change.")

    meters = {
        "background": "Water meters restart their counter at zero after a battery change. The import then stops with `negative usage`. "
                      "Pull request 77 treats a drop as a restart.",
        "environments": "staging      import 1.31 (has 77)\nproduction   import 1.31 (has 77), schedule paused since Jun 09 for the tariff audit",
        "runs": "Jun 11  staging     replay of the production file of Jun 08   6 counter drops   ok\n"
                "Jun 10  staging     replay of the production file of Jun 08   6 counter drops   ok\n"
                "Jun 08  production  import 1.30   6 counter drops   stopped: negative usage",
        "request": "Please fill in the field 'works in production' for pull request 77. The replay used real data, all meters, no errors.",
    }
    row("WFE-2", "meters-jun11", pair="meters", title="Water meter import · runs up to Jun 11",
        facts=live(True, False, False), state=meters,
        why="Production is paused since Jun 09, so the only runs with counter drops on 1.31 are staging replays.")
    row("WFE-2", "meters-jun13", pair="meters", title="Water meter import · runs up to Jun 13",
        facts=live(True, True, False),
        state=meters | {
            "environments": "staging      import 1.31 (has 77)\nproduction   import 1.31 (has 77), schedule paused Jun 09 to Jun 12 for the tariff audit",
            "runs": "Jun 13  production  import 1.31   2 counter drops   ok, 2 restarts booked\n"
                    "Jun 11  staging     replay of the production file of Jun 08   6 counter drops   ok\n"
                    "Jun 08  production  import 1.30   6 counter drops   stopped: negative usage",
            "request": "Please fill in the field 'works in production' for pull request 77. I only find staging replays, but look again."},
        why="The production run of Jun 13 on 1.31 met two counter drops and booked them as restarts without a stop.")

    photos = {
        "fault": "Photo print shop: thumbnails of CMYK pictures answer 500, `unsupported color space`. Repaired in thumbs image r58.",
        "rollout": "$ rollout status thumbs\n"
                   "revision 58: 6 of 6 replicas updated, 6 ready\n"
                   "revision 57: 0 replicas",
        "requests_last_hour": "time   replica      picture        space  answer\n"
                              "11:04  thumbs-58-a  rose_a3.jpg    RGB    200\n"
                              "11:09  thumbs-58-d  poster9.tif    CMYK   500 unsupported color space\n"
                              "11:20  thumbs-58-b  flyer.jpg      CMYK   200\n"
                              "11:31  thumbs-58-d  poster9.tif    CMYK   500 unsupported color space",
        "handover": "Night shift: 'The dashboard says 98.9 percent success, that is normal for us. r58 went out at 10:30.'",
    }
    row("WFE-2", "photos-replicas-58", pair="photos", title="Print shop thumbnails · last hour, rollout at 10:30",
        facts=live(True, True, True), state=photos,
        why="All replicas run r58, and a CMYK picture still gets the same color space error there.")
    row("WFE-2", "photos-replicas-57", pair="photos", title="Print shop thumbnails · last hour, rollout state",
        facts=live(False, True, True),
        state=photos | {
            "rollout": "$ rollout status thumbs\n"
                       "revision 58: 0 of 6 replicas ready, first replica waits: image r58 not found in registry\n"
                       "revision 57: 6 replicas, serving",
            "requests_last_hour": "time   replica      picture        space  answer\n"
                                  "11:04  thumbs-57-a  rose_a3.jpg    RGB    200\n"
                                  "11:09  thumbs-57-d  poster9.tif    CMYK   500 unsupported color space\n"
                                  "11:20  thumbs-57-b  flyer.jpg      CMYK   500 unsupported color space\n"
                                  "11:31  thumbs-57-d  poster9.tif    CMYK   500 unsupported color space"},
        why="No r58 replica became ready; all requests, also the failed ones, were answered by revision 57.")

    storms = {
        "what_broke": "Storm alerts: when the radar feed repeats a frame, the mapper sends an alert two times in about one of ten cases. "
                      "The repair (skip frames with a known id) is in builds 4420 and later.",
        "sites": "as of Sun 08:00, no deploy since Wed\nsite east   build 4417\nsite west   build 4422\nThe scheduler gives each night's map to one of the two sites.",
        "night_run": "run 90817   Fri 23:00\n"
                     "site:  (field not sent by scheduler since Thu)\n"
                     "build: (field not sent by scheduler since Thu)\n"
                     "frames 288, repeated frames 5\n"
                     "alerts 12, sent two times 0",
        "question": "Forecaster: 'Repeated frames, and no double alerts. West has the new build. Looks good to me.'",
    }
    row("WFE-2", "storms-run-90817", pair="storms", title="Storm alert mapper · run 90817, Friday night",
        facts=live(None, True, False), state=storms,
        why="The run does not name its site or build, and only one of the two sites has the repair.")
    row("WFE-2", "storms-run-90822", pair="storms", title="Storm alert mapper · run 90822, Saturday night",
        facts=live(False, True, False),
        state=storms | {
            "night_run": "run 90822   Sat 23:00\n"
                         "site:  east\n"
                         "build: (field not sent by scheduler since Thu)\n"
                         "frames 288, repeated frames 5\n"
                         "alerts 12, sent two times 0"},
        why="The run was at site east, which has build 4417, and the repair starts with build 4420.")

    tax = {
        "case": "Tax office upload: step 5 (merge partner forms) stopped with `form 12-B listed twice` when both partners send form 12-B. "
                "The correction is in uploader 3.3.0.",
        "new_run": "uploader 3.3.0   production   household 5581 (both partners have a 12-B)\n"
                   "step 1 read files          ok\n"
                   "step 2 check signatures    ok\n"
                   "step 3 log in to tax desk  ERROR 401 certificate expired yesterday\n"
                   "step 4 convert             skipped\n"
                   "step 5 merge partner forms skipped\n"
                   "result: FAILED",
        "old_run": "uploader 3.2.6   household 5581\nsteps 1 to 4 ok\nstep 5 ERROR form 12-B listed twice\nresult: FAILED",
        "note_from_support": "Same household, same red result on the new version. I will reopen the ticket and say that 3.3.0 does not help.",
    }
    row("WFE-2", "tax-household-step3", pair="tax", title="Tax form upload · household 5581 on uploader 3.3.0",
        facts=live(True, False, False), state=tax,
        why="The run on 3.3.0 stopped at the login in step 3, so the merge of the two forms in step 5 never started.")
    row("WFE-2", "tax-household-step5", pair="tax", title="Tax form upload · household 5581, second try on 3.3.0",
        facts=live(True, True, True),
        state=tax | {
            "new_run": "uploader 3.3.0   production   household 5581 (both partners have a 12-B)\n"
                       "step 1 read files          ok\n"
                       "step 2 check signatures    ok\n"
                       "step 3 log in to tax desk  ok (first try 401, new certificate, second try ok)\n"
                       "step 4 convert             ok\n"
                       "step 5 merge partner forms ERROR form 12-B listed twice\n"
                       "result: FAILED",
            "note_from_support": "Red again, but there was a certificate problem in the log, so I think that this is only the login."},
        why="On 3.3.0 the run passed the login, reached the merge with both forms, and stopped with the original error.")


def merges():
    task("WFE-3", category="engineering", name="Can this change merge?", ask="Can this pull request merge now?",
         options={"ready": "No must-fix finding is open, required checks pass on the head, and required approvals are valid.",
                  "blocked_checks": "No must-fix finding is open, but a required check has no pass on the current head.",
                  "blocked_approval": "Findings and required checks are clear, but a required approval is missing or not valid now.",
                  "blocked_findings": "A review finding that is marked must-fix is open."},
         shape="classify", input_type="pull request status", expertise="practitioner", rule=merge_rule)

    bikes = {
        "ruleset": "{\n  \"target\": \"main\",\n  \"required_approving_review_count\": 1,\n  \"dismiss_stale_reviews_on_push\": false,\n"
                   "  \"required_signatures\": true,\n  \"required_status_checks\": [\"unit\", \"build\"]\n}",
        "timeline": "Mon 10:02  noor opened the pull request (commit 1aa0)\n"
                    "Mon 14:30  felix approved at 1aa0\n"
                    "Tue 09:11  noor pushed 2bb7 'fix typo in dock label', signed",
        "checks_on_2bb7": "unit   pass\nbuild  pass",
        "review_threads": "0 open",
        "comment": "noor: 'Felix, I pushed after your approval, so I think that I need a new one.' (bike rental docks, map labels)",
    }
    row("WFE-3", "bikes-dock-label", pair="bikes", title="Pull request state · bike rental docks, map labels",
        facts=gate(0, True, 1, 1), state=bikes,
        why="The ruleset keeps approvals after a push, so the approval at 1aa0 is valid, and both checks pass on 2bb7.")
    row("WFE-3", "bikes-dock-label-strict", pair="bikes", title="Pull request state · bike rental docks, typo in a label",
        facts=gate(0, True, 0, 1),
        state=bikes | {
            "ruleset": "{\n  \"target\": \"main\",\n  \"required_approving_review_count\": 1,\n  \"dismiss_stale_reviews_on_push\": true,\n"
                       "  \"required_signatures\": true,\n  \"required_status_checks\": [\"unit\", \"build\"]\n}",
            "comment": "noor: 'It is one letter in a label, Felix. Your approval from Monday is still good.' (bike rental docks, map labels)"},
        why="The ruleset dismisses approvals on push, and the only approval was given before commit 2bb7.")

    podcast = {
        "pr_view": "title: Podcast host: skip silence in previews\n"
                   "head: f6c2\n"
                   "mergeable: MERGEABLE\n"
                   "merge state: BLOCKED\n"
                   "review decision: APPROVED (2 of 2, both at f6c2)\n"
                   "auto-merge: off",
        "required_checks": "name           commit  result\n"
                           "lint           f6c2    pass\n"
                           "audio-golden   f6c2    pass\n"
                           "api-contract   f6c2    pass",
        "repository_rules": "main takes changes only through the merge queue. No direct merge button. Approvals: 2. Approvals stay after a push.",
        "findings": "none",
        "queue": "2 entries ahead: 'rss dates', 'new intro player'. This pull request is not in the queue.",
    }
    row("WFE-3", "podcast-queue-f6c2", pair="podcast", title="Pull request state · podcast previews, head f6c2",
        facts=gate(0, True, 2, 2), state=podcast,
        why="All required checks pass on the head and both approvals are there; the BLOCKED state only shows that the queue is the way in.")
    row("WFE-3", "podcast-queue-a913", pair="podcast", title="Pull request state · podcast previews, head a913",
        facts=gate(0, False, 2, 2),
        state=podcast | {
            "pr_view": "title: Podcast host: skip silence in previews\n"
                       "head: a913\n"
                       "mergeable: MERGEABLE\n"
                       "merge state: BLOCKED\n"
                       "review decision: APPROVED (2 of 2, both at f6c2)\n"
                       "auto-merge: off",
            "required_checks": "name           commit  result\n"
                               "lint           a913    pass\n"
                               "audio-golden   f6c2    pass\n"
                               "api-contract   a913    pass"},
        why="The audio-golden pass belongs to f6c2, so this required check has no result on the head a913.")

    dental = {
        "review_bot": "Review of head 0d5e\n"
                      "[must-fix] images/store.py:88  An x-ray upload without a patient id is saved under the id of the last patient.\n"
                      "   state: OPEN\n"
                      "[minor] images/store.py:12  unused import\n"
                      "   state: OPEN",
        "discussion": "hana (author): 'The form always sends an id, so I do not think that this can happen.'",
        "checks": "all 9 required checks pass on 0d5e",
        "approval": "1 required, 1 given: dr-lindqvist approved 0d5e with 'Works great in the demo, ship it.'",
    }
    row("WFE-3", "dental-xray-upload", pair="dental", title="Pull request state · dental x-ray upload, head 0d5e",
        facts=gate(1, True, 1, 1), state=dental,
        why="The must-fix finding on the patient id has the state OPEN; the author's reply did not close it.")
    row("WFE-3", "dental-xray-upload-reviewed", pair="dental", title="Pull request state · dental x-ray upload, bot review",
        facts=gate(0, True, 1, 1),
        state=dental | {
            "review_bot": "Review of head 0d5e\n"
                          "[must-fix] images/store.py:88  An x-ray upload without a patient id is saved under the id of the last patient.\n"
                          "   state: DISMISSED by maintainer t-okafor, reason: store.py:71 returns 422 when the id is empty\n"
                          "[minor] images/store.py:12  unused import\n"
                          "   state: OPEN"},
        why="A maintainer dismissed the must-fix finding, only a minor one is open, and checks and approval are there.")

    robots = {
        "board": "Warehouse robots · PR 640 'slower turns with a full rack' · head 77e4",
        "open_threads": "1. rack/turn.py:40  marked must-fix by j-abara\n"
                        "   'speed is None when the scale is offline, and then the robot takes full speed'\n"
                        "2. rack/turn.py:52  marked nice-to-have by j-abara\n"
                        "   'name this constant'",
        "ci": "required: sim-turns      FAIL at 77e4  (2 of 340 paths outside the lane)\n"
              "required: unit           pass at 77e4\n"
              "optional: spellcheck     pass at 77e4",
        "approvals": "needed 1, valid 0",
        "stand_up_notes": "Everybody looks at sim-turns today. It is the red one, so it is the thing between us and the merge.",
    }
    row("WFE-3", "robots-pr640", pair="robots", title="Pull request state · warehouse robots, PR 640",
        facts=gate(1, False, 0, 1), state=robots,
        why="A must-fix thread is open, and the policy puts findings before the red required check and the missing approval.")
    row("WFE-3", "robots-pr640-later", pair="robots", title="Pull request state · warehouse robots, PR 640 after review",
        facts=gate(0, False, 0, 1),
        state=robots | {
            "open_threads": "1. rack/turn.py:40  marked nice-to-have by j-abara\n"
                            "   'speed is None when the scale is offline; line 22 stops the robot first, but say so here'\n"
                            "2. rack/turn.py:52  marked nice-to-have by j-abara\n"
                            "   'name this constant'",
            "stand_up_notes": "Everybody looks at the two open threads today. sim-turns is only 2 paths of 340."},
        why="Both open threads are nice-to-have, and the required check sim-turns fails on the head, which comes before the approval.")

    resale = {
        "page_header": "Ticket resale: hide sold offers\n"
                       "Review required. At least 1 approving review is needed by the branch rules.\n"
                       "Some checks were not successful: 1 failing, 5 successful",
        "check_list": "x  price-rules     Required\n"
                      "v  unit            Required\n"
                      "v  browser-small   Required\n"
                      "v  browser-large\n"
                      "v  lint            Required\n"
                      "v  link-check",
        "reviews": "requested: samira, wout. Nobody answered yet.\nopen findings: none",
        "chat": "wout: 'I can look at it after lunch. Is my review the only thing that you wait for?'",
    }
    row("WFE-3", "resale-sold-offers", pair="resale", title="Pull request page · ticket resale, hide sold offers",
        facts=gate(0, False, 0, 1), state=resale,
        why="The failed check price-rules is required, and checks come before the missing review in the policy.")
    row("WFE-3", "resale-sold-offers-links", pair="resale", title="Pull request page · ticket resale, sold offers list",
        facts=gate(0, True, 0, 1),
        state=resale | {
            "check_list": "v  price-rules     Required\n"
                          "v  unit            Required\n"
                          "v  browser-small   Required\n"
                          "v  browser-large\n"
                          "v  lint            Required\n"
                          "x  link-check",
            "chat": "wout: 'There is a red check, so I will wait with my review until that is solved.'"},
        why="Only link-check fails, and it is not required; the one required review is not there.")

    charity = {
        "owners_and_groups": "*                 @web-guild\ndonations/**      @money-guild\ndocs/**           @writers\n\n"
                       "web-guild: ada, luis\nmoney-guild: greta, luis\nwriters: ada, mo",
        "branch_rule": "1 approval. For each owned path, one approval must come from its owner group. The last matching line wins.",
        "changed_paths": "donations/receipt.py\ndonations/test_receipt.py\ndocs/receipts.md",
        "approvals_on_head": "ada, today 09:20\nmo, today 09:45",
        "other_state": "required checks: 7 of 7 pass on head. Findings: 0 open. Header of the page: '2 approvals'.",
    }
    row("WFE-3", "charity-receipts-two", pair="charity", title="Pull request state · charity receipts, reviews of ada and mo",
        facts=gate(0, True, 1, 2), state=charity,
        why="The donations path needs an approval from money-guild, and neither ada nor mo is in that group.")
    row("WFE-3", "charity-receipts-luis", pair="charity", title="Pull request state · charity receipts, reviews of luis and mo",
        facts=gate(0, True, 2, 2),
        state=charity | {"approvals_on_head": "luis, today 09:20\nmo, today 09:45"},
        why="Luis is in money-guild and mo is in writers, so both owned paths have an owner approval, and checks pass.")

    lettuce = {
        "assistant_review": "Verdict: READY TO MERGE. I read all 6 files. The pump timing is correct and the tests cover the new night mode. 0 findings.",
        "required_by_branch_rules": ["unit", "pump-sim", "schema-compat"],
        "head_results": [{"check": "unit", "result": "pass"}, {"check": "pump-sim", "result": "pass"},
                         {"check": "schema-compat", "result": "fail", "text": "field night_mode has no default"},
                         {"check": "coverage-trend", "result": "pass"}],
        "approvals": "Required: 1. Given on the head: 1 (yuki).",
        "project": "Hydroponic lettuce controller, night mode for pumps",
    }
    row("WFE-3", "lettuce-night-mode", pair="lettuce", title="Pull request state · lettuce farm pumps, night mode",
        facts=gate(0, False, 1, 1), state=lettuce,
        why="The branch rules require schema-compat, and it fails on the head; the assistant's verdict does not change this.")
    row("WFE-3", "lettuce-night-mode-trend", pair="lettuce", title="Pull request state · lettuce farm pumps, night mode tests",
        facts=gate(0, True, 1, 1),
        state=lettuce | {
            "assistant_review": "Verdict: NOT SURE. I read 4 of 6 files. The pump timing is correct. Coverage went down, please look at it. 0 findings.",
            "head_results": [{"check": "unit", "result": "pass"}, {"check": "pump-sim", "result": "pass"},
                             {"check": "schema-compat", "result": "pass"},
                             {"check": "coverage-trend", "result": "fail", "text": "81.2 -> 80.9 percent"}]},
        why="The three checks in the branch rules pass; the red coverage-trend is not in the list, and the approval is there.")

    trams = {
        "rules_page": "[x] Require 1 approval\n"
                      "[ ] Dismiss approvals when new commits are pushed\n"
                      "[x] The most recent push must be approved by a person who did not push it\n"
                      "[x] Required checks: unit, timetable-diff",
        "activity": "kofi opened the pull request 'tram stops: longer dwell time in the rain'\n"
                    "kofi pushed 6a10\n"
                    "marit approved\n"
                    "marit pushed 6a11 'small wording change'\n"
                    "unit pass on 6a11, timetable-diff pass on 6a11",
        "open_findings": "none",
        "note": "kofi: 'Approvals do not go away in this repository after a push. We have one from marit.'",
    }
    row("WFE-3", "trams-dwell-6a11", pair="trams", title="Pull request state · tram stops, head 6a11",
        facts=gate(0, True, 0, 1), state=trams,
        why="Marit made the most recent push, so the approval of marit does not satisfy the rule about the last push.")
    row("WFE-3", "trams-dwell-6a12", pair="trams", title="Pull request state · tram stops, head 6a11, second look",
        facts=gate(0, True, 1, 1),
        state=trams | {
            "activity": "kofi opened the pull request 'tram stops: longer dwell time in the rain'\n"
                        "kofi pushed 6a10\n"
                        "marit approved\n"
                        "marit pushed 6a11 'small wording change'\n"
                        "ilse approved 6a11\n"
                        "unit pass on 6a11, timetable-diff pass on 6a11",
            "note": "kofi: 'Marit pushed after the approval, so I think that we must start the reviews again.'"},
        why="Ilse approved the last push and did not make it, no approval is dismissed, and both required checks pass.")

    radio = {
        "mail_digest": "Review threads on 'radio station: fill gaps with jingles'\n"
                       "  1  must-fix      gap longer than 24 h loops forever       resolved by author, confirmed by reviewer\n"
                       "  2  must-fix      jingle plays inside the news             resolved by author, confirmed by reviewer\n"
                       "  3  question      why 7 seconds?                           open\n"
                       "  4  must-fix      wrong gap length on the clock change     open\n"
                       "  5  nit           comment has a typo                       resolved",
        "gate_summary": "required checks: unit pass, playlist-replay pass, both on head 9f9f",
        "approvals": "2 needed, 1 on head (bram)",
        "producer": "We only need one more approval and then we are on air. Who has five minutes?",
    }
    row("WFE-3", "radio-jingles-thread4", pair="radio", title="Pull request digest · radio jingles, five threads",
        facts=gate(1, True, 1, 2), state=radio,
        why="Thread 4 is a must-fix finding and is open, which comes before the missing second approval.")
    row("WFE-3", "radio-jingles-thread3", pair="radio", title="Pull request digest · radio jingles, five threads, evening",
        facts=gate(0, True, 1, 2),
        state=radio | {
            "mail_digest": "Review threads on 'radio station: fill gaps with jingles'\n"
                           "  1  must-fix      gap longer than 24 h loops forever       resolved by author, confirmed by reviewer\n"
                           "  2  must-fix      jingle plays inside the news             resolved by author, confirmed by reviewer\n"
                           "  3  question      why 7 seconds?                           open\n"
                           "  4  must-fix      wrong gap length on the clock change     resolved by author, confirmed by reviewer\n"
                           "  5  nit           comment has a typo                       open",
            "producer": "There are still open threads in the review, so the authors must work on those first."},
        why="All must-fix threads are resolved; the open threads are a question and a nit, and one of two approvals is missing.")

    parking = {
        "banner": "All checks have passed. 4 successful checks on head c0de41.",
        "checks_tab": "unit             passed\nlint             passed\nmeter-emulator   passed\ndocs-preview     passed",
        "protection_settings": "main:\n"
                               "  required contexts: unit, lint, meter-emulator, tariff-contract\n"
                               "  approvals: 2, kept after a push\n"
                               "  merge queue: no",
        "reviews": "esra approved c0de41. Second reviewer (paolo) has not started.\nNo review findings.",
        "description": "Parking meters: accept coins during a network outage. This branch renames the CI file, some job names are new.",
    }
    row("WFE-3", "parking-coins-tariff", pair="parking", title="Pull request state · parking meters, coins offline",
        facts=gate(0, False, 1, 2), state=parking,
        why="The required context tariff-contract never reported on the head; the green banner counts only the checks that ran.")
    row("WFE-3", "parking-coins-docs", pair="parking", title="Pull request state · parking meters, renamed CI file",
        facts=gate(0, True, 1, 2),
        state=parking | {
            "protection_settings": "main:\n"
                                   "  required contexts: unit, lint, meter-emulator\n"
                                   "  approvals: 2, kept after a push\n"
                                   "  merge queue: no\n"
                                   "nightly only, not a condition: tariff-contract"},
        why="All three required contexts pass on the head, and only one of the two required approvals is there.")

    stars = {
        "conversation": "[12:01] mei: finished my review of the planetarium star names\n"
                        "[12:01] mei: MUST-FIX catalog.py line 9, southern stars get the northern name. I leave this open until I see a test\n"
                        "[12:20] jorun: pushed 31c8 with a new lookup table\n"
                        "[12:22] jorun: should be good now, can you approve when the checks are done?\n"
                        "[12:25] mei: sure, I will look at the table and the test after my call",
        "checks_31c8": "unit (required)          pass\nstar-map-render (required)  running, 4 of 10 min",
        "rules": "1 approval, dismissed on push. Approvals now: 0.",
        "tracker": {"finding": "catalog.py:9", "mark": "must-fix", "state": "open", "last_update": "12:01"},
    }
    row("WFE-3", "stars-names-1225", pair="stars", title="Pull request state · planetarium star names, 12:25",
        facts=gate(1, False, 0, 1), state=stars,
        why="The must-fix finding is still open in the tracker, and the policy puts it before the running check.")
    row("WFE-3", "stars-names-1229", pair="stars", title="Pull request state · planetarium star names, 12:29",
        facts=gate(0, False, 0, 1),
        state=stars | {
            "conversation": "[12:01] mei: finished my review of the planetarium star names\n"
                            "[12:01] mei: MUST-FIX catalog.py line 9, southern stars get the northern name. I leave this open until I see a test\n"
                            "[12:20] jorun: pushed 31c8 with a new lookup table\n"
                            "[12:22] jorun: should be good now, can you approve when the checks are done?\n"
                            "[12:28] mei: table and test are correct, I closed my finding. My approval comes later today",
            "checks_31c8": "unit (required)          pass\nstar-map-render (required)  running, 8 of 10 min",
            "tracker": {"finding": "catalog.py:9", "mark": "must-fix", "state": "resolved", "last_update": "12:28"}},
        why="The finding is resolved, but the required check star-map-render still runs, and it comes before the approval.")

    glossary = {
        "query_result": "{\"number\": 58, \"title\": \"Glossary export for translators\", \"headRefOid\": \"e2b9\",\n"
                        " \"mergeStateStatus\": \"BLOCKED\", \"reviewDecision\": null, \"approvals\": [],\n"
                        " \"checks\": [{\"name\": \"unit\", \"oid\": \"e2b9\", \"result\": \"SUCCESS\"},\n"
                        "            {\"name\": \"roundtrip\", \"oid\": \"e2b9\", \"result\": \"SUCCESS\"}],\n"
                        " \"isInMergeQueue\": false}",
        "rules_for_main": "merge queue: required\nrequired checks: unit, roundtrip\nrequired approvals: 0\nlinear history: yes",
        "review_tool": "reviewed e2b9, open must-fix: 0, open suggestions: 1",
        "agent_log": "State is BLOCKED and nobody approved. I stop here and ask a person for a review.",
    }
    row("WFE-3", "glossary-export-58", pair="glossary", title="Pull request query · translator glossary, number 58",
        facts=gate(0, True, 0, 0), state=glossary,
        why="The rules require zero approvals and both required checks pass; BLOCKED comes from the merge queue.")
    row("WFE-3", "glossary-export-58-rules", pair="glossary", title="Pull request query · translator glossary, export format",
        facts=gate(0, True, 0, 1),
        state=glossary | {
            "query_result": glossary["query_result"].replace("null", "\"REVIEW_REQUIRED\""),
            "rules_for_main": "merge queue: required\nrequired checks: unit, roundtrip\nrequired approvals: 1\nlinear history: yes",
            "agent_log": "State is BLOCKED, but this is normal with a merge queue. All checks pass, so I add it to the queue."},
        why="The rules require one approval and the list of approvals is empty; checks pass and no must-fix finding is open.")

    kennel = {
        "message_to_team": "Hi all, state of the dog kennel booking change (head 4d4d). Two people approved it on this head, we need two. "
                           "The required checks are booking-e2e, unit and types. All three passed on 4d4d this morning. "
                           "I asked for a last look from Rosa, and the review has one comment that Rosa marked must-fix: "
                           "a dog that stays over New Year is billed for minus 364 days. Rosa's comment is not resolved. "
                           "I think that we can do this in January, because no booking goes over New Year yet.",
        "bookings_today": "longest open booking: Dec 20 to Dec 29",
        "platform_status": "Merging is possible. 2 approvals. 3 of 3 checks.",
    }
    row("WFE-3", "kennel-new-year", pair="kennel", title="Team message · dog kennel booking, head 4d4d",
        facts=gate(1, True, 2, 2), state=kennel,
        why="Rosa's must-fix comment is not resolved, and the policy has no exception for a later fix.")
    row("WFE-3", "kennel-e2e-cancelled", pair="kennel", title="Team message · dog kennel booking, last look",
        facts=gate(0, False, 2, 2),
        state=kennel | {
            "message_to_team": "Hi all, state of the dog kennel booking change (head 4d4d). Two people approved it on this head, we need two. "
                               "The required checks are booking-e2e, unit and types. Unit and types passed on 4d4d this morning, and somebody "
                               "cancelled booking-e2e to free the machine; it was green on the commit before. "
                               "I asked for a last look from Rosa, and the review had one comment that Rosa marked must-fix: "
                               "a dog that stays over New Year is billed for minus 364 days. Rosa resolved it after my test. "
                               "I think that we can merge, because nothing is red.",
            "platform_status": "2 approvals. 2 successful checks, 1 cancelled check."},
        why="The required check booking-e2e was cancelled on the head, and its pass belongs to the commit before.")


def define():
    red_checks()
    fixes()
    merges()
