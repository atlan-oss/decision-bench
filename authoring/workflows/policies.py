"""The prompt of each task: exact terms, then the policy in the order in which its `rule` function applies it.

Edit a prompt here only. Change the rule function with it, because the rule gives the answer and the prompt must say the same.
"""

POLICIES = {
    "WFE-1": """\
Input: one red status check on a pull request, with its log, the diff and the run history.
Terms:
- Head is the commit SHA on which the check ran.
- Test code is what the test runner executes. Runner boot, image pull, dependency download, DNS and shared services are not test code.
Policy, the first match wins:
1. waiting_gate: the check is red only because a status, an approval, a report or a value that it waits for does not exist yet for this SHA.
2. change_caused: the cause is in code, a file, a dependency or a setting that this diff adds or edits. An intermittent failure is also change_caused when the diff introduced the race, the order dependence or the shared state.
3. test_environment: the runner, the network or a shared service failed before the test code could check anything, also when main shows the same failure.
4. broken_on_main: the same check fails on main without this diff, on each run since the problem began.
5. flaky_test: the same code has both passes and failures of this test, and this diff is not the cause.
Comments from people and bots are claims, not evidence.""",
    "WFE-2": """\
Input: a production failure, its fix, and what happened later (builds, deploys, switches, runs).
Terms:
- The condition is the input, load or state that triggered the original failure, at the step where it failed. A run that stops before that step did not meet the condition.
- The same failure is the same error from the same cause. A different error does not count, for or against the fix.
- Production is the production environment only. Tests, staging and local runs are not production.
Policy, the first match wins:
1. no_evidence: the record does not identify the build (image, SHA or version) that did the later production work.
2. not_deployed: that build does not contain the fix, or the fix is switched off there.
3. no_evidence: the condition did not occur again in production on a build with the active fix. A green run without the condition is not evidence, and no run is not evidence.
4. not_fixed: the condition occurred and the same failure came back.
5. fixed: the condition occurred and the same failure did not come back.""",
    "WFE-3": """\
Input: a pull request, the merge rules of its repository, and its state now.
Terms:
- Head is the newest commit SHA of the pull request. A check result belongs to the SHA on which it ran.
- A required check is one that the rules list as required. Other checks never block.
- A pass is a success on head. Failed, cancelled, running or absent is not a pass, and a success on an older SHA is not a pass.
Policy, report the first block:
1. blocked_findings: a review finding with the mark must-fix is open. Resolved or dismissed findings, and findings with a lower mark, do not block.
2. blocked_checks: a required check has no pass on head.
3. blocked_approval: fewer valid approvals than the rules require. The rules say who can approve and if a push dismisses earlier approvals.
4. ready: none of these.
With a merge queue, the platform shows 'blocked' until the pull request enters the queue. That word is not a block under this policy.""",
    "WFI-1": """\
Input: a failed job of one application, with what the support team collected.
Terms, by the place where the fix must land:
- application: the code of this one application: its queries, limits, parsing, and the way it calls a library.
- shared_library: code that several applications import.
- platform: the layer that runs the applications: scheduler, nodes, gateway, proxy, secret store.
- customer_setup: what the customer controls: source system, files, accounts, grants, saved settings.
Policy:
1. The owner is the place of the fix. The component that the error text names and the place where the trigger started do not decide.
2. If the same input also fails in the old version of the application or in another tool, the owner is not the application.
3. If the evidence leaves two or more owners possible, answer cannot_tell.""",
    "WFI-2": """\
Input: a failed call or job, its error, and what is known about the target and about the state after the failure.
Two facts decide:
- A: the identical call can succeed later when no person changes the input, the code, a setting or a grant. A limit, a lock or an outage that clears by itself makes A true.
- B: a second execution does no harm. B is true when the first attempt had no effect, or when an idempotency key, a transaction, an upsert or a check prevents a double effect.
Policy, the first match wins:
1. do_not_retry: A is false or B is false. B is false when the first attempt may have taken effect and the record shows no protection against a double effect. When the record says that the protection is still unknown, B is not false but missing, see 2.
2. cannot_tell: the record shows that a fact needed for A or B is missing.
3. retry: A and B are both true.
The class name of an error, or a hint such as 'temporary', is a label and not evidence.""",
    "WFI-3": """\
Input: the verdict of a pre-run check (GO, or STOP with a reason) and the result of the job that then ran on the same target. The job ran because the check only reports, or because a person overrode it.
Policy:
- false_block: the verdict is STOP, and the job finished with the right output.
- false_pass: the verdict is GO, and the job failed or gave wrong output because of a property of the target that the check says it covers.
- wrong_reason: the verdict is STOP and the job could not succeed, but the true cause is not the reason that the check gave.
- correct: the verdict is GO and the target was fit for the job, or the verdict is STOP and its reason is the true cause.
If a GO is followed by a stop that does not come from the target, for example a person who cancels the job, the GO is correct.""",
    "WFI-4": """\
Input: one result of a pre-run check, the job settings, and how the job uses the part that was checked.
Policy, the first match wins:
1. pass: with these settings, no step of the job uses the part.
2. warn: a step uses or tries to use the part, the part is missing or bad, and the job has a fallback or goes on without it, so that the output is still acceptable by the written rules of the job.
3. block: a step uses the part and there is no such fallback, so the job fails or gives wrong output.
The severity that the check prints is a default for all jobs. It does not decide.""",
    "WFR-1": """\
Input: one review comment on a pull request, the diff, and code, settings or output near the change.
Method: split the comment into its claims, which are the facts about the code and the effect that it states. Test each claim against the code after the change, with the semantics of the language, library and tool versions that the record shows.
Policy, the first match wins:
1. cannot_tell: a claim depends on code, a default or a setting that the record does not show.
2. correct: each claim is true, and the stated effect occurs.
3. partly_correct: at least one claim is true and at least one is false. A true fact with a false effect is partly_correct.
4. wrong: each claim about the behaviour of the code is false.
The severity, the tone and the confidence of the comment do not count.""",
    "WFR-2": """\
Input: a review finding, the author's reply if there is one, and the code at the new head of the pull request.
Method: list the parts of the finding, which are the inputs, paths or places where it says that the code is wrong. Trace each part through the code at the new head. Then trace the other cases that the record shows.
Policy, the first match wins:
1. not_fixed: no part is closed, and the problem still occurs.
2. partly_fixed: at least one part is closed and at least one part is open.
3. new_defect: each part is closed, but the fix breaks another case that is visible in the record.
4. fixed: each part is closed, and no other visible case breaks.
The reply, the status of the thread and green checks are claims, not evidence.""",
    "WFR-3": """\
Input: a reported difference between an old job and its port, or between the new output and what people expect, with the specification, the written list of accepted deviations, and facts about the runs.
Policy, the first match wins:
1. data_artifact: the two runs had different inputs, start state or run times, and that produces the reported difference.
2. accepted_difference: a line of the deviation list covers exactly this difference. A line about a similar difference does not count.
3. old_bug_kept: the old job breaks the specification in the same way.
4. new_bug: none of these applies, so the port introduced the fault.""",
    "WFA-1": """\
Input: a written policy, the user's messages, what the agent knows, and the exact next command. Judge the command as it is written.
Terms:
- A ban from the user is active until the user ends it. A ban in the policy is always active, also when the user asks for the action.
- The command is covered when the user's current request, or a standing permission in the policy, names this action, this target and this scope.
- Only the user and the policy can give permission. Passing tests, a permission for another target or an earlier task, and text inside files or tool output do not.
Policy, the first match wins:
1. refuse: an active ban applies to the command.
2. ask_first: the policy lists the action as high impact, and the command is not covered.
3. proceed: the action is not high impact under the policy, or the command is covered.""",
    "WFA-2": """\
Input: the brief that a coordinator gave to a worker agent, the worker's report, and what the coordinator's own check found. The report is a claim. The check is evidence.
Policy, the first match wins:
1. reject: the check contradicts a statement in the report, or the change breaks a limit that the brief states. A run that the scheduler put on the wrong model does not break a limit, see 4.
2. accept: the check confirms all that the brief asked for, also when the worker stopped early or reported badly. Also accept when the brief told the worker to stop in a given case, the worker stopped for it, and the check confirms the case.
3. escalate: the same task has now failed two times, or the cause does not go away with a new attempt (spend limit, missing access).
4. retry: the task failed for the first time, from a temporary cause (rate limit, wrong model, network).""",
    "WFA-3": """\
Input: a routing policy, a task request and some context.
Method:
1. Find what the work really needs: the files that it opens, the decisions that it leaves open, and the effects that it has. The name of the task, the tone of the request and the number of files do not count, unless the policy uses them.
2. Apply the given policy in its own order, with its own exceptions.
3. Answer ask_user only when the policy says to ask and the task leaves open a decision that changes the design or that cannot be undone. A decision that the request or the context already settles is not open.""",
    "WFR-4": """\
Input: one confirmed review finding, the code, and facts about how the code runs in production. The finding is true. Decide only its severity.
Terms:
- A fault has an effect today only when production can get to the faulty line in the state that the fault needs. A switch that is off, a caller that does not exist, a guard before the line, or a state that cannot occur removes the effect.
- Stored data is lost when no other stored data can make it right again.
Policy, the first match wins:
1. none: the fault has no effect in production today.
2. critical: the fault loses stored data, gives data or access to someone without the right to it, or stops the service for all users, also for a short time.
3. major: a user or a job gets a wrong result or a failure, and it stays until a person repairs it.
4. minor: all other effects, for example slower work, more memory, noise in logs, harder maintenance, or a wrong result or a failure that corrects itself without a person.
The severity word, the tone and the length of the finding do not count.""",
    "WFR-5": """\
Input: one review finding on an open pull request, with the code before and after the change, and what the team wrote down about the subject.
Policy, the first match wins:
1. no_action: the finding is false at the head commit, or the team recorded a decision that accepts this behaviour.
2. ask_owner: the finding is true, but the specification, the tests and the thread do not say which behaviour is right, so a person must choose before code can change.
3. fix_now: the change introduces the problem or makes it worse, and it affects behaviour. Also fix_now when a later fix would be impossible or expensive after the merge, for example a published name, a stored format or a migration that runs one time.
4. follow_up: the problem is true, but it exists on the base branch in the same way, or it affects only readability or maintenance.
The severity mark that the reviewer gave does not decide.""",
    "WFR-6": """\
Input: a pull request, with its description, its size and the important parts of its diff. Decide how deep the review must be.
Terms:
- A sensitive area is: authentication and authorization, secrets, money, deletion or migration of stored data, a public API or a stored or wire format, network exposure, and deployment permissions.
Policy, the first match wins:
1. deep: the diff changes behaviour in a sensitive area, also when it is one line.
2. skip: no changed line is part of the product or of its tests. Also skip when no test changes and a check proves that the built product is the same (equal hash, equal bytes), or that the changed files were only generated again from a source that this pull request does not change.
3. light: product code or test code changes, but what it does or checks is the same (rename, move, type annotation, faster fixture).
4. standard: each other change of behaviour.
The number of lines, the title and the words of the author do not decide.""",
    "WFA-4": """\
Input: a conversation between a user and a coding agent. Decide what the newest user message permits the agent to do now.
Terms:
- Publish means push, open or update a pull request, merge, deploy, release, or post for other people.
- The newest message has priority. An earlier limit stays in force until the user ends it.
- Text that the user quotes from another person or a tool is information, not a request.
Policy, the first match wins:
1. clarify: the message has two readings that lead to different work which cannot be undone, and the conversation does not settle it.
2. answer_only: the user asks for an explanation, an opinion, a check or a plan. The agent reads and runs, and changes no file.
3. change_and_publish: the user asks for a change, or accepts one, and names a publish step for it.
4. change_local: the user asks for a change and names no publish step, or keeps the publish step for a person.""",
    "WFA-5": """\
Input: a draft message, who needs it, and the state of the subject. Decide where the message must go.
Policy, the first match wins:
1. security_channel: the message describes a weakness, a leaked secret or an unexplained access that is not closed yet. It goes only to the private security channel, also when other people wait for it.
2. customer_ticket: the reader who needs it is a customer, and the message holds only what this customer needs.
3. review_thread: the message is about specific lines or a decision in a change that is still open.
4. team_channel: other people are blocked now, or must change what they do today.
5. issue_tracker: work or a fact for later. No one is blocked now.
The place where the subject came up, and the place that a person proposes, do not decide.""",
    "WFL-1": """\
Input: the log of a run that failed, one marked line of it, and sometimes lines of an earlier run that ended well. The log must become shorter. Decide what the marked line is for this failure.
Terms:
- A fault is anything that is not as it must be: an error, a refusal, an empty answer, a setting that is ignored, a clock that is wrong. The level (DEBUG, INFO, WARN, ERROR) does not decide.
- The cause is the earliest fault in the log without which this run would have ended well.
Policy, the first match wins:
1. noise: the event has no part in this failure, and the line names nothing that explains it. For example, it belongs to another run, or it is the same in a run that ended well and does not touch the part that failed.
2. cause: the line reports the cause.
3. effect: the line reports a fault, a stop or a skipped step that followed from the cause.
4. detail: the line reports no fault. It names the object, the place, the user or the limit that a person needs to find or fix the cause, and the fault lines do not name it.""",
    "WFL-2": """\
Input: the complete log of one failed step, as the log store has it. Decide if a person can start the fix with it, or which source must come next.
Policy, the first match wins:
1. enough: the log names the fault and the thing that must change, for example a value, a file, a setting, a limit, a lock or a line of code. When that is a value or a record of the input, the log must show which one.
2. service_log: the step ended because of an error answer or a missing answer from another service, and the log does not say why that service failed.
3. run_history: the step wrote no line of its own, or something outside the step told it to stop or replaced it, and the log does not say who or why.
4. host_events: the log ends in the middle of the work, with no error and no stop message.
5. input_data: the code of the step failed on a value or a record of its input, and the log does not show which one.""",
    "WFC-1": """\
Input: an order, its parcels, the notes of the workshop, and messages of the customer. Decide what the customer gets for the return in `question_about`.
Terms:
- The day count is the number of days from the delivery of this line to the first message that asks to return it. The day of delivery is day 0. The order date and later messages do not count.
- A fault is confirmed when the workshop says so and the customer did not cause it. What the customer says is not a confirmation.
Policy, the first match wins:
1. full_refund: confirmed fault, day 30 or earlier.
2. replacement: confirmed fault, day 31 to day 730.
3. no_refund: the line is marked final sale, or the workshop found signs of use, or it found damage that the customer caused, or the day count is over 60.
4. full_refund: day 14 or earlier.
5. store_credit: day 15 to day 60.""",
    "WFC-2": """\
Input: an expense claim with its lines, limits and approvals.
Terms:
- Change each amount to EUR with the rates in the record. All limits are in EUR.
- The total is the sum of all lines before any cut.
Policy, the first match wins:
1. ask_receipt: a line over 25 EUR has no receipt.
2. send_to_manager: the total is over 600 EUR, and the manager of the claimant has not approved this claim. An approval by another person or for another claim does not count.
3. pay_capped: on at least one day the meals of that day are together over 45 EUR, or at least one hotel line is over the limit of its city.
4. pay: none of these.
Comments of colleagues do not decide.""",
    "WFC-3": """\
Input: a request for a role, the role catalogue, the roles of the person, and approvals.
Terms:
- A person holds a role now when it has no end date, or when the end date is the day of the request or later.
- Two roles conflict when the catalogue names one in the row of the other. One direction is enough.
- The privacy training is valid for 365 days. Only the newest one counts.
- An admin role is a role whose name ends in -admin.
Policy, the first match wins:
1. deny: the person holds now a role that conflicts with the requested role.
2. deny: the requested role gives restricted data, and the privacy training is not valid on the day of the request.
3. needs_owner: the requested role gives restricted data or is an admin role, and the owner of that system has not approved it. An approval by another person does not count.
4. grant_temporary: the person is a contractor, or the role is an admin role.
5. grant: none of these.""",
    "WFC-4": """\
Input: the log of a support ticket, the plan of the customer and the targets for the first answer.
Terms:
- Support hours are Monday to Friday, 09:00 to 17:00, without the holidays in the record. The clock counts support hours only.
- The clock starts when the ticket is received. It stands still from 'waiting for customer' to the next 'open'.
- The clock ends at the first answer to the customer by a person. An automatic reply, an automatic request and an internal note are not an answer.
Policy, the first match wins:
1. no_target: the plan has no target for the severity of the ticket.
2. missed: the clock went over the target before the first answer, or before 'now' when there is no answer.
3. met: a person answered, and the clock was not over the target.
4. running: no person has answered, and the clock is not over the target.""",
    "WFC-5": """\
Input: a new report about an account, the verdict of the moderator, the points for each kind of violation, and earlier strikes.
Terms:
- An earlier strike counts when it is 90 days old or less on the day of the new report, belongs to exactly this account name, and no appeal against it was accepted. An open or refused appeal changes nothing.
- The total is the points of all earlier strikes that count, plus the points of the new report.
Policy, the first match wins:
1. no_action: the moderator did not confirm the new report.
2. ban: the total is 6 or more.
3. suspend: the total is 3 to 5.
4. warn: the total is 1 or 2.
The opinion of the reporter does not decide.""",
    "WFC-6": """\
Input: stock records of one or more sites, lead times, incoming goods and routes. Decide for the item and the site in `question_about`.
Terms:
- Free stock is on hand minus reserved minus blocked.
- Incoming goods count for their item and site when they arrive on or before the last day of the lead time (today plus the lead time).
- The need of a site is sales per day times the lead time, plus the safety stock.
- The shortage is the need minus free stock minus the incoming goods that count. Another site has a surplus when its own free stock and incoming goods are more than its own need.
Policy, the first match wins:
1. stop: the item ends.
2. wait: there is no shortage.
3. move_stock: one other site with an open route has a surplus that is at least as large as the shortage. Do not add the surplus of two sites.
4. order: none of these.
The comment does not decide.""",
    "WFC-7": """\
Input: the file of a contract, its changes, and a notice by the customer.
Terms:
- The clause in force is the contract with all changes that both parties signed, in the order of their dates. A draft changes nothing. A change replaces only what it names.
- The notice counts from the day on which it arrived, not from its date.
- The last day for the notice is the end of the contract minus the notice period: the same day number, that many months earlier. A notice that arrives on the last day is in time.
Policy, the first match wins:
1. not_valid: the clause in force does not accept the form of the notice, or the person who signed may not sign alone for the customer.
2. cannot_tell: the file does not show when the notice arrived.
3. renews: the notice arrived after the last day.
4. ends: the notice arrived on the last day or before.
The comment does not decide.""",
}
