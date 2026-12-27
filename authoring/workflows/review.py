"""review: is a review comment true, is a finding closed at the new head, and why a ported job disagrees with the old one.

The state shows code, output and what people said about them. The answer follows from the code and the output only.
"""
from textwrap import dedent

from . import row, task


def text(block):
    return dedent(block).strip("\n")


def claim_rule(facts):
    if not facts["decider_shown"]:
        return "cannot_tell"
    if all(facts["statements"]):
        return "correct"
    return "partly_correct" if any(facts["statements"]) else "wrong"


def finding_rule(facts):
    if facts["parts_closed"] == 0:
        return "not_fixed"
    if facts["parts_closed"] < facts["parts"]:
        return "partly_fixed"
    return "new_defect" if facts["breaks_other_case"] else "fixed"


def parity_rule(facts):
    if facts["runs_explain_it"]:
        return "data_artifact"
    if facts["on_deviation_list"]:
        return "accepted_difference"
    return "old_bug_kept" if facts["old_job_same_fault"] else "new_bug"


def define():
    claims()
    findings()
    parity()


def claims():
    task("WFR-1", category="engineering", name="Is the review comment right?", ask="Is this review comment right?",
         options={"correct": "Each statement in the comment is true, and the stated effect does occur.",
                  "partly_correct": "One statement is true and another is false, or the fact is true and the stated effect is false.",
                  "wrong": "What the comment says about the behaviour of the code is false.",
                  "cannot_tell": "The code or setting that decides it is not in the record."},
         shape="verify", input_type="review comment and diff", expertise="practitioner", abstain="cannot_tell", rule=claim_rule)

    refund = {
        "comment": "If one refund call rejects, the refunds that come later in `lines` never reach the payment gateway. "
                   "The service desk screen also gets a 500 in that case, even when some of the money did go out.",
        "diff": "",
        "route": text("""
            app.post("/orders/:id/cancel", async (req, res) => {
              try {
                const order = await orders.load(req.params.id);
                await refundLines(order.lines);
                res.status(204).end();
              } catch (err) {
                log.error({ err }, "cancel failed");
                res.status(500).json({ error: "refund_failed" });
              }
            });"""),
        "gateway.ts": text("""
            export async function refund(paymentId: string, cents: number): Promise<void> {
              const res = await fetch(`${BASE}/payments/${paymentId}/refunds`, {
                method: "POST",
                body: JSON.stringify({ cents }),
              });
              if (!res.ok) throw new GatewayError(res.status);
            }"""),
    }
    row("WFR-1", "refund-lines-map", pair="refund-lines", title="Review comment · order cancel route in a garden shop",
        facts={"statements": [False, True], "decider_shown": True},
        state=refund | {"diff": text("""
             export async function refundLines(lines: Line[]) {
            -  for (const line of lines) {
            -    await gateway.refund(line.paymentId, line.cents);
            -  }
            +  await Promise.all(lines.map((line) => gateway.refund(line.paymentId, line.cents)));
             }""")},
        why="`map` starts every refund call before any of them can reject, so later refunds do reach the gateway; the 500 is real.")
    row("WFR-1", "refund-lines-loop", pair="refund-lines", title="Review comment · order cancel route after a loop rewrite",
        facts={"statements": [True, True], "decider_shown": True},
        state=refund | {"diff": text("""
             export async function refundLines(lines: Line[]) {
            -  await Promise.all(lines.map((line) => gateway.refund(line.paymentId, line.cents)));
            +  for (const line of lines) {
            +    await gateway.refund(line.paymentId, line.cents);
            +  }
             }""")},
        why="The loop waits for each refund, so a rejection leaves the loop before the later calls start, and the route answers 500.")

    poll = {
        "ci": text("""
            $ go version
            go version go1.24.3 linux/amd64
            $ go build ./...
            $ go test ./...
            ok      example.test/hub/poll     0.412s
            ok      example.test/hub/store    0.198s"""),
        "diff": text("""
             func (h *Hub) PollAll(ctx context.Context, sensors []Sensor) error {
            +    g, ctx := errgroup.WithContext(ctx)
                 for _, s := range sensors {
            -        v, err := h.read(ctx, s.Addr)
            -        if err != nil {
            -            return fmt.Errorf("read %s: %w", s.ID, err)
            -        }
            -        if err := h.store.Put(ctx, s.ID, v); err != nil {
            -            return err
            -        }
            +        g.Go(func() error {
            +            v, err := h.read(ctx, s.Addr)
            +            if err != nil {
            +                return fmt.Errorf("read %s: %w", s.ID, err)
            +            }
            +            return h.store.Put(ctx, s.ID, v)
            +        })
                 }
            -    return nil
            +    return g.Wait()
             }"""),
        "comment": "All of these closures share one `s`. A reading can be saved under the ID of a different sensor, and "
                   "one sensor can be polled twice while another is not polled at all.",
    }
    row("WFR-1", "sensor-poll-a", pair="sensor-poll", title="Review comment · parallel polling in a greenhouse sensor hub",
        facts={"statements": [True, True], "decider_shown": True},
        state=poll | {"go.mod": text("""
            module example.test/hub

            go 1.21

            require golang.org/x/sync v0.7.0""")},
        why="go.mod sets language version 1.21, where a range loop has one shared variable, whatever toolchain builds it.")
    row("WFR-1", "sensor-poll-b", pair="sensor-poll", title="Review comment · parallel polling in a cold-store sensor hub",
        facts={"statements": [False, False], "decider_shown": True},
        state=poll | {"go.mod": text("""
            module example.test/hub

            go 1.23

            require golang.org/x/sync v0.7.0""")},
        why="go.mod sets language version 1.23; since 1.22 each iteration has its own `s`, so the closures do not share it.")
    row("WFR-1", "sensor-poll-c", pair="sensor-poll", title="Review comment · parallel polling in a fish-farm sensor hub",
        facts={"statements": [None, None], "decider_shown": False},
        state=poll | {"go.mod": "(not loaded: the module file is two folders above this service and has no change in this pull request. "
                                "The last known edit is from the platform group, \"set the go line for all services\".)"},
        why="The `go` line in go.mod decides if the loop variable is shared; the file is not loaded, and the toolchain version does not settle it.")

    overdue_tables = text("""
        CREATE TABLE loans (id bigint PRIMARY KEY, member_id bigint NOT NULL, due_on date NOT NULL);
        CREATE TABLE desk_returns (
          id         bigint PRIMARY KEY,
          loan_id    bigint REFERENCES loans (id),
          scanned_at timestamptz NOT NULL
        );

         id  | loan_id |       scanned_at
        -----+---------+------------------------
         771 |    5120 | 2025-02-03 10:14:09+00
         772 |         | 2025-02-03 10:15:40+00
         773 |    5098 | 2025-02-03 10:21:33+00""")
    overdue_comment = ("A walk-in return has no loan, so `desk_returns.loan_id` does hold NULLs. With one such row in the table this "
                       "query gives back zero rows, and no overdue letter goes out.")
    row("WFR-1", "overdue-letters-a", pair="overdue-letters", title="Review comment · overdue query of a town library (PostgreSQL)",
        facts={"statements": [True, True], "decider_shown": True},
        state={"diff": text("""
             -- the letter job prints one letter for each row
             SELECT l.id, l.member_id
             FROM loans l
            -LEFT JOIN desk_returns r ON r.loan_id = l.id
             WHERE l.due_on < current_date
            -  AND r.id IS NULL;
            +  AND l.id NOT IN (SELECT r.loan_id FROM desk_returns r);"""),
               "tables": overdue_tables, "comment": overdue_comment},
        why="Row 772 has a NULL loan_id, and NOT IN over a list with a NULL is never true, so the query returns nothing.")
    row("WFR-1", "overdue-letters-b", pair="overdue-letters", title="Review comment · overdue query of a school library (PostgreSQL)",
        facts={"statements": [True, False], "decider_shown": True},
        state={"diff": text("""
             -- the letter job prints one letter for each row
             SELECT l.id, l.member_id
             FROM loans l
            -LEFT JOIN desk_returns r ON r.loan_id = l.id
             WHERE l.due_on < current_date
            -  AND r.id IS NULL;
            +  AND NOT EXISTS (SELECT 1 FROM desk_returns r WHERE r.loan_id = l.id);"""),
               "tables": overdue_tables, "comment": overdue_comment},
        why="Row 772 does have a NULL loan_id, but NOT EXISTS only skips that row; the overdue loans still come back.")

    docs_comment = ("Think of two merges to main, one shortly after the other. The second run cancels the first one while it is still copying files, "
                    "and the handbook site stays half updated until the second run ends.")
    row("WFR-1", "handbook-publish-a", pair="handbook-publish", title="Review comment · publish workflow of a staff handbook",
        facts={"statements": [False, False], "decider_shown": True},
        state={"comment": docs_comment,
               ".github/workflows/publish.yml (after)": text("""
                   name: publish-handbook
                   on:
                     push:
                       branches: [main]
                   concurrency:
                     group: publish-${{ github.ref }}-${{ github.run_id }}
                     cancel-in-progress: true
                   jobs:
                     publish:
                       runs-on: ubuntu-latest
                       steps:
                         - uses: actions/checkout@v4
                         - run: make site
                         - run: ./scripts/copy-site.sh build/ "$SITE_TARGET\""""),
               "diff": text("""
                   +concurrency:
                   +  group: publish-${{ github.ref }}-${{ github.run_id }}
                   +  cancel-in-progress: true"""),
               "description": "Adds a concurrency block as the build guide asks. A normal run takes about four minutes; the copy step is the last 20 seconds."},
        why="The group name holds the run id, so each run is alone in its group and cancel-in-progress has nothing to cancel.")
    row("WFR-1", "handbook-publish-b", pair="handbook-publish", title="Review comment · publish workflow moved to a shared file",
        facts={"statements": [None, None], "decider_shown": False},
        state={"comment": docs_comment,
               ".github/workflows/publish.yml (after)": text("""
                   name: publish-handbook
                   on:
                     push:
                       branches: [main]
                   jobs:
                     publish:
                       uses: example-org/ci-shared/.github/workflows/site-publish.yml@v3
                       with:
                         build: make site
                         target: handbook"""),
               "diff": text("""
                   -concurrency:
                   -  group: publish-${{ github.ref }}
                   -  cancel-in-progress: false
                    jobs:
                      publish:
                   -    runs-on: ubuntu-latest
                   -    steps:
                   -      - uses: actions/checkout@v4
                   -      - run: make site
                   -      - run: ./scripts/copy-site.sh build/ "$SITE_TARGET"
                   +    uses: example-org/ci-shared/.github/workflows/site-publish.yml@v3
                   +    with:
                   +      build: make site
                   +      target: handbook"""),
               "description": "Moves us to the shared publish file. The concurrency block goes away here because site-publish.yml has its own. "
                              "A normal run takes about four minutes; the copy step is the last 20 seconds."},
        why="The concurrency group and the cancel setting are now in site-publish.yml of another repository, and the record does not show it.")

    charge_diff = text("""
         def charge(invoice, gateway):
             try:
                 return gateway.capture(invoice.id, invoice.total_cents)
        -    except GatewayError:
        -        return False
        +    except GatewayError as exc:
        +        log.warning("capture failed for invoice %s: %s", invoice.id, exc)
        +        return None""")
    charge_comment = ("On a gateway error `charge` now gives back None, where it gave back False before. `settle` does not notice "
                      "that and marks the invoice as paid.")
    row("WFR-1", "dental-invoice-a", pair="dental-invoice", title="Review comment · card capture in a dental billing job",
        facts={"statements": [True, True], "decider_shown": True},
        state={"diff billing/charge.py": charge_diff, "comment": charge_comment,
               "billing/settle.py (no change)": text("""
                   def settle(invoice, gateway):
                       receipt = charge(invoice, gateway)
                       if receipt is False:
                           invoice.status = "retry"
                           invoice.save()
                           return
                       invoice.status = "paid"
                       invoice.receipt = receipt
                       invoice.save()"""),
               "gateway docs": "capture(invoice_id, cents) -> str. Returns the receipt number, for example \"R-20418\". Raises GatewayError "
                               "when the bank declines or does not answer."},
        why="`settle` only tests `receipt is False`; None passes that test and the invoice gets the status paid.")
    row("WFR-1", "dental-invoice-b", pair="dental-invoice", title="Review comment · card capture in an optician billing job",
        facts={"statements": [True, False], "decider_shown": True},
        state={"diff billing/charge.py": charge_diff, "comment": charge_comment,
               "billing/settle.py (no change)": text("""
                   def settle(invoice, gateway):
                       receipt = charge(invoice, gateway)
                       if not receipt:
                           invoice.status = "retry"
                           invoice.save()
                           return
                       invoice.status = "paid"
                       invoice.receipt = receipt
                       invoice.save()"""),
               "gateway docs": "capture(invoice_id, cents) -> str. Returns the receipt number, for example \"R-20418\". Raises GatewayError "
                               "when the bank declines or does not answer."},
        why="The return value did change to None, but `if not receipt` catches None as well as False and sets the status to retry.")
    row("WFR-1", "dental-invoice-c", pair="dental-invoice", title="Review comment · card capture in a vet billing job",
        facts={"statements": [True, None], "decider_shown": False},
        state={"diff billing/charge.py": charge_diff, "comment": charge_comment,
               "search for charge( in the repo": text("""
                   billing/charge.py:12:def charge(invoice, gateway):
                   billing/settle.py:41:    receipt = charge(invoice, gateway)
                   tests/test_charge.py:9:    assert charge(invoice, FakeGateway(ok=True)) == "R-1"
                   (one line for each match; settle.py has no change in this pull request)"""),
               "gateway docs": "capture(invoice_id, cents) -> str. Returns the receipt number, for example \"R-20418\". Raises GatewayError "
                               "when the bank declines or does not answer."},
        why="The lines of `settle` that test the receipt are not shown; only the call on line 41 is, so the second statement stays open.")

    tank_comment = "An alarm level of 0 is lost here. `||` takes it for a missing value, so the tank is saved with the default of 10."
    tank_form = text("""
        <label>Alarm level (%)
          <input name="alarm_level" type="number" min="0" max="100" placeholder="10">
        </label>
        <small>Leave empty for the default. Use 0 to get an alarm only when the tank is dry.</small>""")
    row("WFR-1", "tank-level-a", pair="tank-level", title="Review comment · settings form for farm water tanks",
        facts={"statements": [False, False], "decider_shown": True},
        state={"comment": tank_comment, "form": tank_form, "diff": text("""
             export async function saveTank(req: Request, id: string) {
               const body = new URLSearchParams(await req.text());
               await db.tanks.update(id, {
                 name: body.get("name") ?? "",
            -    alarmLevel: 10,
            +    alarmLevel: Number(body.get("alarm_level") || "10"),
               });
               return new Response(null, { status: 204 });
             }""")},
        why="The form value is the string \"0\", which is truthy, so `||` keeps it and Number gives 0.")
    row("WFR-1", "tank-level-b", pair="tank-level", title="Review comment · settings form for rooftop water tanks",
        facts={"statements": [True, True], "decider_shown": True},
        state={"comment": tank_comment, "form": tank_form, "diff": text("""
             export async function saveTank(req: Request, id: string) {
               const body = new URLSearchParams(await req.text());
            +  const level = Number(body.get("alarm_level"));
               await db.tanks.update(id, {
                 name: body.get("name") ?? "",
            -    alarmLevel: 10,
            +    alarmLevel: level || 10,
               });
               return new Response(null, { status: 204 });
             }""")},
        why="Here `level` is already the number 0, which is falsy, so `level || 10` stores 10.")

    podium_comment = "`append` on `podium` writes into the array behind `scores`. The player in fourth place is replaced by the guest in the table that we save."
    podium_caller = text("""
        podium, table := Standings(scores, houseGuest)
        if err := screen.Show(podium); err != nil {
            return err
        }
        return archive.Save(week, table)""")
    row("WFR-1", "quiz-podium-a", pair="quiz-podium", title="Review comment · weekly standings of a pub quiz app",
        facts={"statements": [True, True], "decider_shown": True},
        state={"diff": text("""
             // Standings returns the podium with the house guest on the end, and the full table.
             func Standings(scores []Entry, guest Entry) (podium, table []Entry) {
                 if len(scores) < 4 {
                     return scores, scores
                 }
            -    podium = make([]Entry, 0, 4)
            -    podium = append(podium, scores[:3]...)
            -    podium = append(podium, guest)
            +    podium = append(scores[:3], guest)
                 return podium, scores
             }"""), "caller": podium_caller, "comment": podium_comment,
               "tests": "TestStandingsPodium checks the four podium names. TestStandingsShort checks a table of two. Both pass."},
        why="`scores[:3]` keeps the capacity of `scores`, so append writes the guest into index 3 of the same array.")
    row("WFR-1", "quiz-podium-b", pair="quiz-podium", title="Review comment · weekly standings of a chess club app",
        facts={"statements": [False, False], "decider_shown": True},
        state={"diff": text("""
             // Standings returns the podium with the house guest on the end, and the full table.
             func Standings(scores []Entry, guest Entry) (podium, table []Entry) {
                 if len(scores) < 4 {
                     return scores, scores
                 }
            -    podium = make([]Entry, 0, 4)
            -    podium = append(podium, scores[:3]...)
            -    podium = append(podium, guest)
            +    podium = append(scores[:3:3], guest)
                 return podium, scores
             }"""), "caller": podium_caller, "comment": podium_comment,
               "tests": "TestStandingsPodium checks the four podium names. TestStandingsShort checks a table of two. Both pass."},
        why="`scores[:3:3]` limits the capacity to 3, so append must copy to a new array and `scores` does not change.")

    visit_schema = text("""
        clinics(id, name)
        visits(id, clinic_id, starts_on date, status)
          status is one of: booked, done, cancelled""")
    visit_comment = "Two problems. (1) A clinic that had no visits in March is missing from the result. (2) Cancelled visits are in the count."
    row("WFR-1", "march-visits-a", pair="march-visits", title="Review comment · monthly visit report for physiotherapy clinics",
        facts={"statements": [True, True], "decider_shown": True},
        state={"schema": visit_schema, "query after the change": text("""
            SELECT c.name, count(v.id) AS visits
            FROM clinics c
            LEFT JOIN visits v ON v.clinic_id = c.id
            WHERE v.starts_on >= DATE '2025-03-01'
              AND v.starts_on <  DATE '2025-04-01'
            GROUP BY c.name
            ORDER BY visits DESC, c.name;"""),
               "query before the change": "The same SELECT with an inner JOIN and the same two date conditions.",
               "comment": visit_comment,
               "pull request text": "Uses LEFT JOIN so that quiet clinics show up in the report. The regional office wants one line for each clinic."},
        why="The date conditions in WHERE drop the NULL side of the left join, and no condition removes cancelled visits.")
    row("WFR-1", "march-visits-b", pair="march-visits", title="Review comment · monthly visit report for eye clinics",
        facts={"statements": [False, True], "decider_shown": True},
        state={"schema": visit_schema, "query after the change": text("""
            SELECT c.name, count(v.id) AS visits
            FROM clinics c
            LEFT JOIN visits v ON v.clinic_id = c.id
              AND v.starts_on >= DATE '2025-03-01'
              AND v.starts_on <  DATE '2025-04-01'
            GROUP BY c.name
            ORDER BY visits DESC, c.name;"""),
               "query before the change": "The same SELECT with an inner JOIN and the same two date conditions.",
               "comment": visit_comment,
               "pull request text": "Uses LEFT JOIN so that quiet clinics show up in the report. The regional office wants one line for each clinic."},
        why="The date conditions are part of ON, so a quiet clinic stays with a count of 0; cancelled visits are still counted.")

    printer = {
        "comment": "`timeout=None` switches the limit off. A printer that accepts the connection and then goes silent holds this worker for good.",
        "diff worker/labels.py": text("""
             def print_label(job):
                 client = PrinterClient(job.printer_host)
            -    reply = client.send(job, timeout=5)
            +    reply = client.send(job, timeout=None)
                 if not reply.startswith(b"OK"):
                     raise PrintFailed(job.id, reply)"""),
        "worker.toml": "queue = \"labels\"\nprocesses = 2\njob_time_limit = 0    # 0 = none",
    }
    row("WFR-1", "label-printer-a", pair="label-printer", title="Review comment · label printing worker in a bakery warehouse",
        facts={"statements": [False, False], "decider_shown": True},
        state=printer | {"labelkit/client.py": text("""
            class PrinterClient:
                def __init__(self, host, default_timeout=15):
                    self.host = host
                    self.default_timeout = default_timeout

                def send(self, job, timeout=None):
                    limit = self.default_timeout if timeout is None else timeout
                    with socket.create_connection((self.host, 9100), timeout=limit) as conn:
                        conn.sendall(job.payload)
                        return conn.recv(64)""")},
        why="In `send`, None means the default of 15 seconds, and that limit also applies to `recv`, so the worker does not hang.")
    row("WFR-1", "label-printer-b", pair="label-printer", title="Review comment · label printing worker in a wine warehouse",
        facts={"statements": [None, None], "decider_shown": False},
        state=printer | {"imports and lock file": text("""
            worker/labels.py:3:  from labelkit import PrinterClient

            [[package]]
            name = "labelkit"
            version = "4.2.0"
            source = { registry = "https://packages.example.test/simple" }

            >>> help(PrinterClient.send)
            send(self, job, timeout=None)
                Send one job and return the first reply bytes.
                timeout: seconds. For None see 'Timeouts' in the manual.""")},
        why="What None means is decided inside labelkit, and the help text only points to a manual that is not in the record.")

    route_log = text("""
        09:14:02 INFO  boot      image=route-planner:2.8 cpu=2 mem=4Gi
        09:14:02 INFO  tables    loading road tables from volume
        09:14:49 INFO  tables    1/2 regions ready
        09:15:30 INFO  tables    2/2 regions ready
        09:15:30 INFO  http      listening on :8080""")
    route_comment = "The kubelet restarts this container before the road tables are loaded, so it never gets ready."
    row("WFR-1", "route-planner-a", pair="route-planner", title="Review comment · probes of a delivery route planner",
        facts={"statements": [False], "decider_shown": True},
        state={"staging log, same image and limits": route_log, "comment": route_comment, "diff": text("""
                 livenessProbe:
                   httpGet: { path: /healthz, port: 8080 }
            -      initialDelaySeconds: 180
                   periodSeconds: 10
                   failureThreshold: 3
            +    startupProbe:
            +      httpGet: { path: /healthz, port: 8080 }
            +      periodSeconds: 5
            +      failureThreshold: 30""")},
        why="The startup probe allows 30 x 5 = 150 seconds and holds back the liveness probe; the load takes 88 seconds.")
    row("WFR-1", "route-planner-b", pair="route-planner", title="Review comment · probes of a school bus route planner",
        facts={"statements": [True], "decider_shown": True},
        state={"staging log, same image and limits": route_log, "comment": route_comment, "diff": text("""
                 livenessProbe:
                   httpGet: { path: /healthz, port: 8080 }
            -      initialDelaySeconds: 180
                   periodSeconds: 10
                   failureThreshold: 3
            +    startupProbe:
            +      httpGet: { path: /healthz, port: 8080 }
            +      periodSeconds: 5
            +      failureThreshold: 12""")},
        why="The startup probe gives up after 12 x 5 = 60 seconds, but the server only listens after 88 seconds.")

    scan_comment = ("In Python `$` also matches just before a newline at the end of the text. So a scan that ends in a newline gets "
                    "through this check, and the newline becomes part of the archive file name.")
    scan_diff = text("""
        +CODE = re.compile(r"^[A-Z]{2}-\\d{4}$")
        +
         def archive_path(code):
        +    if not CODE.match(code):
        +        raise BadCode(code)
             return ARCHIVE / f"{code}.pdf\"""")
    scan_notes = "archive_path has one caller, store_page. The scanner firmware is not in this repository; its manual says that each scan ends with LF."
    row("WFR-1", "archive-scan-a", pair="archive-scan", title="Review comment · barcode check in a museum archive tool",
        facts={"statements": [True, True], "decider_shown": True},
        state={"comment": scan_comment, "diff": scan_diff, "caller (no change)": text("""
            def store_page(port, page):
                code = port.readline().decode("ascii")
                target = archive_path(code)
                target.write_bytes(page)
                log.info("stored %s", target.name)"""), "notes": scan_notes},
        why="`readline` keeps the LF, `$` accepts it, and the f-string puts it into the file name.")
    row("WFR-1", "archive-scan-b", pair="archive-scan", title="Review comment · barcode check in a land registry tool",
        facts={"statements": [True, False], "decider_shown": True},
        state={"comment": scan_comment, "diff": scan_diff, "caller (no change)": text("""
            def store_page(port, page):
                code = port.readline().decode("ascii").strip()
                target = archive_path(code)
                target.write_bytes(page)
                log.info("stored %s", target.name)"""), "notes": scan_notes},
        why="The remark about `$` is true, but the only caller strips the line first, so no newline reaches the file name.")

    signup_code = text("""
         def sign_up(conn, email, name):
             email = email.strip().lower()
        +    with conn.transaction():
        +        found = conn.execute("SELECT id FROM members WHERE email = %s", (email,)).fetchone()
        +        if found:
        +            raise AlreadyMember(email)
        +        conn.execute("INSERT INTO members (email, name) VALUES (%s, %s)", (email, name))
        -    legacy_api.create_member(email, name)""")
    signup_comment = ("Two sign-ups with the same address at the same moment can both get past the SELECT. The club then has two member "
                      "rows for one email.")
    row("WFR-1", "club-signup-a", pair="club-signup", title="Review comment · member sign-up of a rowing club",
        facts={"statements": [True, False], "decider_shown": True},
        state={"diff": signup_code, "comment": signup_comment, "database": "PostgreSQL 16, default isolation level (read committed)",
               "\\d members": text("""
                    Column |  Type  | Nullable |             Default
                   --------+--------+----------+----------------------------------
                    id     | bigint | not null | generated by default as identity
                    email  | text   | not null |
                    name   | text   | not null |
                   Indexes:
                       "members_pkey" PRIMARY KEY, btree (id)
                       "members_email_key" UNIQUE CONSTRAINT, btree (email)""")},
        why="Both can pass the SELECT at read committed, but the unique constraint on email makes the second INSERT fail.")
    row("WFR-1", "club-signup-b", pair="club-signup", title="Review comment · member sign-up of a climbing club",
        facts={"statements": [True, None], "decider_shown": False},
        state={"diff": signup_code, "comment": signup_comment, "database": "PostgreSQL 16, default isolation level (read committed)",
               "about the table": text("""
                   $ grep -rn "members" migrations/
                   migrations/0007_events.sql:4:  member_id bigint NOT NULL REFERENCES members (id)

                   The table itself was made by the old membership system. Its schema scripts are with the previous supplier
                   and were never copied to this repository.""")},
        why="A unique constraint on email would stop the second row, and the record shows that the table definition is not available.")


def findings():
    task("WFR-2", category="engineering", name="Is the finding fixed now?", ask="What is the state of this finding now?",
         options={"fixed": "Each part of the finding is closed, and no other visible case breaks.",
                  "partly_fixed": "One part of the finding is closed, and another part is still open.",
                  "not_fixed": "The problem that the finding describes still occurs.",
                  "new_defect": "The finding is closed, but the fix breaks another case that the record shows."},
         shape="classify", input_type="review finding and new code", expertise="practitioner", rule=finding_rule)

    stock_finding = ("One bad line in the supplier file stops the whole import. Please skip a bad line, and tell the pharmacist "
                     "which lines were left out.")
    stock_page = text("""
        <p>Saved: {{ result.saved }}</p>
        {% if result.rejected %}
        <h3>Lines left out</h3>
        <ul>{% for number, reason in result.rejected %}<li>line {{ number }}: {{ reason }}</li>{% endfor %}</ul>
        {% endif %}""")
    row("WFR-2", "stock-import-a", pair="stock-import", title="Finding after a new push · stock import of a hospital pharmacy",
        facts={"parts": 2, "parts_closed": 2, "breaks_other_case": False},
        state={"finding": stock_finding, "reply": "Pushed something for this, have a look.", "head: importer.py": text("""
            def import_stock(path):
                result = ImportResult(saved=0, rejected=[])
                with open(path, newline="") as handle:
                    reader = csv.DictReader(handle)
                    for line in reader:
                        number = reader.line_num
                        try:
                            item = StockItem(line["sku"], int(line["qty"]), date.fromisoformat(line["expires"]))
                        except (KeyError, TypeError, ValueError) as exc:
                            log.info("line %s: %s", number, exc)
                            result.rejected.append((number, str(exc)))
                            continue
                        repo.upsert(item)
                        result.saved += 1
                return result"""), "head: result page": stock_page},
        why="A bad line is skipped with `continue`, and it goes into `rejected`, which the result page lists.")
    row("WFR-2", "stock-import-b", pair="stock-import", title="Finding after a new push · stock import of a village pharmacy",
        facts={"parts": 2, "parts_closed": 1, "breaks_other_case": False},
        state={"finding": stock_finding, "reply": "Pushed something for this, have a look.", "head: importer.py": text("""
            def import_stock(path):
                result = ImportResult(saved=0, rejected=[])
                with open(path, newline="") as handle:
                    reader = csv.DictReader(handle)
                    for line in reader:
                        number = reader.line_num
                        try:
                            item = StockItem(line["sku"], int(line["qty"]), date.fromisoformat(line["expires"]))
                        except (KeyError, TypeError, ValueError) as exc:
                            log.info("line %s: %s", number, exc)
                            continue
                        repo.upsert(item)
                        result.saved += 1
                return result"""), "head: result page": stock_page},
        why="Bad lines are skipped, but nothing fills `rejected`, so the page never tells the pharmacist about them.")

    seats = {
        "finding": "A double click on Book sends two orders. A second click must do nothing while the first order is on its way.",
        "thread": "author: used a ref so it does not wait for a render\nbot: 1 conversation unresolved",
    }
    row("WFR-2", "seat-booking-a", pair="seat-booking", title="Finding after a new push · seat booking page of a theatre",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state=seats | {"SeatCheckout.tsx at head": text("""
            export function SeatCheckout({ seats }: Props) {
              const busy = useRef(false);
              const [error, setError] = useState<string | null>(null);

              async function submit() {
                if (busy.current) return;
                busy.current = true;
                setError(null);
                try {
                  const order = await createOrder(seats);
                  navigate(`/orders/${order.id}`);
                } catch {
                  setError("We could not book these seats.");
                } finally {
                  busy.current = false;
                }
              }

              return (
                <>
                  <button onClick={submit}>Book</button>
                  {error && <p role="alert">{error} <button onClick={submit}>Try again</button></p>}
                </>
              );
            }""")},
        why="The ref blocks a second click during the request, and `finally` releases it, so Try again works after an error.")
    row("WFR-2", "seat-booking-b", pair="seat-booking", title="Finding after a new push · seat booking page of a ferry line",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": True},
        state=seats | {"SeatCheckout.tsx at head": text("""
            export function SeatCheckout({ seats }: Props) {
              const busy = useRef(false);
              const [error, setError] = useState<string | null>(null);

              async function submit() {
                if (busy.current) return;
                busy.current = true;
                setError(null);
                try {
                  const order = await createOrder(seats);
                  busy.current = false;
                  navigate(`/orders/${order.id}`);
                } catch {
                  setError("We could not book these seats.");
                }
              }

              return (
                <>
                  <button onClick={submit}>Book</button>
                  {error && <p role="alert">{error} <button onClick={submit}>Try again</button></p>}
                </>
              );
            }""")},
        why="Double clicks are blocked, but after a failed order `busy` stays true, so the Try again button does nothing.")

    parcel_finding = ("When the carrier answers 404 or 503, the response body stays open and the connection cannot go back to the pool. "
                      "On a day with many unknown codes the service runs out of sockets.")
    row("WFR-2", "parcel-track-a", pair="parcel-track", title="Finding after a new push · carrier client of a parcel tracker",
        facts={"parts": 1, "parts_closed": 0, "breaks_other_case": False},
        state={"finding": parcel_finding, "reply": "Good catch! Fixed: the close is a defer now, so it runs on every return.",
               "checks": "build pass, unit pass, lint pass", "head: carrier/client.go": text("""
            func (c *Client) Track(ctx context.Context, code string) (*Parcel, error) {
                req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.base+"/parcels/"+url.PathEscape(code), nil)
                if err != nil {
                    return nil, err
                }
                resp, err := c.http.Do(req)
                if err != nil {
                    return nil, err
                }
                if resp.StatusCode != http.StatusOK {
                    return nil, fmt.Errorf("track %s: status %d", code, resp.StatusCode)
                }
                defer drainAndClose(resp.Body)   // reads the rest, then closes

                var p Parcel
                if err := json.NewDecoder(resp.Body).Decode(&p); err != nil {
                    return nil, fmt.Errorf("track %s: %w", code, err)
                }
                return &p, nil
            }""")},
        why="The return for a status other than 200 comes before the defer statement, so that body still stays open.")
    row("WFR-2", "parcel-track-b", pair="parcel-track", title="Finding after a new push · carrier client of a flower courier",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state={"finding": parcel_finding, "reply": "Good catch! Fixed: the close is a defer now, so it runs on every return.",
               "checks": "build pass, unit pass, lint pass", "head: carrier/client.go": text("""
            func (c *Client) Track(ctx context.Context, code string) (*Parcel, error) {
                req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.base+"/parcels/"+url.PathEscape(code), nil)
                if err != nil {
                    return nil, err
                }
                resp, err := c.http.Do(req)
                if err != nil {
                    return nil, err
                }
                defer drainAndClose(resp.Body)   // reads the rest, then closes
                if resp.StatusCode != http.StatusOK {
                    return nil, fmt.Errorf("track %s: status %d", code, resp.StatusCode)
                }

                var p Parcel
                if err := json.NewDecoder(resp.Body).Decode(&p); err != nil {
                    return nil, fmt.Errorf("track %s: %w", code, err)
                }
                return &p, nil
            }""")},
        why="The defer comes directly after the error check, before the status check, so each response body is closed.")

    gym = {
        "finding": "A member with two active plans counts as two in `active_members`. Each person must count one time.",
        "sample": text("""
            member | branch | plan_code | monthly_fee | ends_on
            -------+--------+-----------+-------------+--------
            101    | North  | SWIM      | 25.00       |
            101    | North  | WEIGHTS   | 30.00       |
            102    | North  | SWIM      | 25.00       |
            103    | North  | SWIM      | 25.00       |"""),
        "used by": "Branch dashboard: tile \"Active members\" and tile \"Monthly income\" (the sum of all fees that members pay).",
    }
    row("WFR-2", "gym-count-a", pair="gym-count", title="Finding after a new push · branch figures of a gym chain",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state=gym | {"query at head": text("""
            SELECT m.branch,
                   count(DISTINCT m.id) AS active_members,
                   sum(p.monthly_fee)   AS monthly_income
            FROM members m
            JOIN plans p ON p.member_id = m.id
            WHERE p.ends_on IS NULL
            GROUP BY m.branch;"""), "reply": "(no reply, thread open for 6 days)"},
        why="count(DISTINCT m.id) gives 3 for the sample, and the income is still the full 105.00.")
    row("WFR-2", "gym-count-b", pair="gym-count", title="Finding after a new push · branch figures of a climbing hall chain",
        facts={"parts": 1, "parts_closed": 0, "breaks_other_case": False},
        state=gym | {"query at head": text("""
            SELECT t.branch,
                   count(*)           AS active_members,
                   sum(t.monthly_fee) AS monthly_income
            FROM (
              SELECT DISTINCT m.id, m.branch, p.plan_code, p.monthly_fee
              FROM members m
              JOIN plans p ON p.member_id = m.id
              WHERE p.ends_on IS NULL
            ) t
            GROUP BY t.branch;"""), "reply": "Added DISTINCT on the member id."},
        why="DISTINCT works on the whole row with plan_code in it, so member 101 still gives two rows and the count is 4.")
    row("WFR-2", "gym-count-c", pair="gym-count", title="Finding after a new push · branch figures of a swimming pool chain",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": True},
        state=gym | {"query at head": text("""
            SELECT m.branch,
                   count(DISTINCT m.id)        AS active_members,
                   sum(DISTINCT p.monthly_fee) AS monthly_income
            FROM members m
            JOIN plans p ON p.member_id = m.id
            WHERE p.ends_on IS NULL
            GROUP BY m.branch;"""), "reply": "Added DISTINCT, the tile now shows 3 for the sample."},
        why="The member count is right, but sum(DISTINCT fee) adds 25.00 only one time and gives 55.00 where members pay 105.00.")

    backup_finding = ("Two problems with the nightly backup. When one run is slow, the next one starts next to it and both write to the same "
                      "folder. And a run that hangs is never stopped: last month one was still there after nine days.")
    row("WFR-2", "nightly-backup-a", pair="nightly-backup", title="Finding after a new push · nightly backup of a radio archive",
        facts={"parts": 2, "parts_closed": 1, "breaks_other_case": False},
        state={"finding": backup_finding, "cronjob.yaml at head": text("""
            apiVersion: batch/v1
            kind: CronJob
            metadata:
              name: archive-backup
            spec:
              schedule: "30 1 * * *"
              concurrencyPolicy: Forbid
              startingDeadlineSeconds: 7200
              jobTemplate:
                spec:
                  backoffLimit: 1
                  template:
                    spec:
                      restartPolicy: Never
                      containers:
                        - name: backup
                          image: registry.example.test/backup:3.1
                          args: ["--target", "/mnt/archive"]
                          volumeMounts: [{name: archive, mountPath: /mnt/archive}]
                      volumes:
                        - name: archive
                          persistentVolumeClaim: {claimName: archive}"""),
               "reply": "Both done: no overlap any more, and there is a two hour deadline. A normal run takes 40 minutes."},
        why="Forbid stops the overlap, but startingDeadlineSeconds only limits a late start; nothing ends a run that hangs.")
    row("WFR-2", "nightly-backup-b", pair="nightly-backup", title="Finding after a new push · nightly backup of a photo archive",
        facts={"parts": 2, "parts_closed": 2, "breaks_other_case": False},
        state={"finding": backup_finding, "cronjob.yaml at head": text("""
            apiVersion: batch/v1
            kind: CronJob
            metadata:
              name: archive-backup
            spec:
              schedule: "30 1 * * *"
              concurrencyPolicy: Forbid
              jobTemplate:
                spec:
                  activeDeadlineSeconds: 7200
                  backoffLimit: 1
                  template:
                    spec:
                      restartPolicy: Never
                      containers:
                        - name: backup
                          image: registry.example.test/backup:3.1
                          args: ["--target", "/mnt/archive"]
                          volumeMounts: [{name: archive, mountPath: /mnt/archive}]
                      volumes:
                        - name: archive
                          persistentVolumeClaim: {claimName: archive}"""),
               "reply": "Both done: no overlap any more, and there is a two hour deadline. A normal run takes 40 minutes."},
        why="Forbid stops the overlap, and activeDeadlineSeconds on the job ends a run after two hours.")

    feed_finding = "The feed URL holds a token, and we write it to the log: at the start of each fetch, and one more time when the feed answers with an error."
    feed_notes = "log.exception writes the message and the traceback. Errors that http.get raises itself hold the host name only."
    row("WFR-2", "timetable-feed-a", pair="timetable-feed", title="Finding after a new push · timetable feed of a bus station display",
        facts={"parts": 2, "parts_closed": 1, "breaks_other_case": False},
        state={"head: feed.py": text("""
            class FeedError(Exception):
                def __init__(self, status, url):
                    super().__init__(f"feed answered {status} for {url}")


            def redact(url):
                return url.split("?", 1)[0]


            def fetch(url):
                log.info("fetch %s", redact(url))
                response = http.get(url)
                if response.status != 200:
                    raise FeedError(response.status, url)
                return response.json()


            def refresh(station):
                try:
                    station.timetable = fetch(station.feed_url)
                except FeedError:
                    log.exception("refresh failed for %s", station.name)"""),
               "finding": feed_finding, "notes": feed_notes,
               "reply": "Added redact() for the log lines. station.feed_url looks like https://feeds.example.test/v2/stops?token=..."},
        why="The start line is redacted, but FeedError still gets the full URL and log.exception writes that message.")
    row("WFR-2", "timetable-feed-b", pair="timetable-feed", title="Finding after a new push · timetable feed of a harbour display",
        facts={"parts": 2, "parts_closed": 2, "breaks_other_case": False},
        state={"head: feed.py": text("""
            class FeedError(Exception):
                def __init__(self, status, url):
                    super().__init__(f"feed answered {status} for {url}")


            def redact(url):
                return url.split("?", 1)[0]


            def fetch(url):
                log.info("fetch %s", redact(url))
                response = http.get(url)
                if response.status != 200:
                    raise FeedError(response.status, redact(url))
                return response.json()


            def refresh(station):
                try:
                    station.timetable = fetch(station.feed_url)
                except FeedError:
                    log.exception("refresh failed for %s", station.name)"""),
               "finding": feed_finding, "notes": feed_notes,
               "reply": "Added redact() for the log lines. station.feed_url looks like https://feeds.example.test/v2/stops?token=..."},
        why="Both the start line and the FeedError message now get the URL without its query, so the token is in neither.")

    price = {
        "finding": "The cache key is only the SKU. A visitor who pays in EUR can get the number that was stored for a GBP visitor.",
        "code that the finding is about": text("""
            def price_for(sku, currency):
                hit = cache.get(sku)
                if hit is not None:
                    return hit
                price = catalogue.quote(sku, currency)
                cache.set(sku, price, ttl=86400)
                return price


            def on_price_change(event):
                cache.delete(event.sku)"""),
    }
    row("WFR-2", "price-cache-a", pair="price-cache", title="Finding after a new push · price cache of a bicycle parts shop",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": True},
        state=price | {"reply": "Done, see the last commit. I also ran the shop locally in GBP and EUR and both show the right number.",
                       "code at head": text("""
            CURRENCIES = ("GBP", "EUR", "SEK")


            def price_for(sku, currency):
                key = f"{sku}:{currency}"
                hit = cache.get(key)
                if hit is not None:
                    return hit
                price = catalogue.quote(sku, currency)
                cache.set(key, price, ttl=86400)
                return price


            def on_price_change(event):
                cache.delete(event.sku)""")},
        why="The key now has the currency, but on_price_change deletes the old key form, so a changed price stays stale for a day.")
    row("WFR-2", "price-cache-b", pair="price-cache", title="Finding after a new push · price cache of a camping gear shop",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state=price | {"reply": "Done, see the last commit. I also ran the shop locally in GBP and EUR and both show the right number.",
                       "code at head": text("""
            CURRENCIES = ("GBP", "EUR", "SEK")


            def price_for(sku, currency):
                key = f"{sku}:{currency}"
                hit = cache.get(key)
                if hit is not None:
                    return hit
                price = catalogue.quote(sku, currency)
                cache.set(key, price, ttl=86400)
                return price


            def on_price_change(event):
                for currency in CURRENCIES:
                    cache.delete(f"{event.sku}:{currency}")""")},
        why="The key has the currency, and a price change deletes the key of each currency.")

    sms_finding = "A message that gets a 400 or a 422 from the text message gateway is sent five times. The message is invalid, so it must fail at once."
    sms_runbook = ("Every day at 08:00 the reminders go out together and the gateway answers some of them with 429 and a Retry-After header. "
                   "The client waits and sends again. No other part of the system repeats a reminder.")
    row("WFR-2", "sms-retry-a", pair="sms-retry", title="Finding after a new push · reminder texts of a blood bank",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": True},
        state={"runbook, section Reminders": sms_runbook, "finding": sms_finding, "head: send.ts": text("""
            export async function send(req: Request, tries = 5): Promise<Response> {
              for (let n = 1; ; n++) {
                const res = await fetch(req.clone());
                if (res.status < 500 || n === tries) return res;
                await sleep(waitMs(res, n));
              }
            }

            function waitMs(res: Response, n: number): number {
              const after = Number(res.headers.get("retry-after"));
              return after > 0 ? after * 1000 : 250 * 2 ** n;
            }"""), "before": "The line was: if (res.ok || n === tries) return res;", "reply": "Only server errors are repeated now."},
        why="400 and 422 now fail at once, but 429 is also below 500, so the morning reminders are no longer sent again.")
    row("WFR-2", "sms-retry-b", pair="sms-retry", title="Finding after a new push · reminder texts of a tax office",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state={"runbook, section Reminders": sms_runbook, "finding": sms_finding, "head: send.ts": text("""
            export async function send(req: Request, tries = 5): Promise<Response> {
              for (let n = 1; ; n++) {
                const res = await fetch(req.clone());
                const again = res.status >= 500 || res.status === 429;
                if (!again || n === tries) return res;
                await sleep(waitMs(res, n));
              }
            }

            function waitMs(res: Response, n: number): number {
              const after = Number(res.headers.get("retry-after"));
              return after > 0 ? after * 1000 : 250 * 2 ** n;
            }"""), "before": "The line was: if (res.ok || n === tries) return res;", "reply": "Only server errors are repeated now."},
        why="400 and 422 return at once, and 429 is still repeated, as the runbook needs; the reply is only less exact than the code.")

    gate = {
        "finding": "The status page loops over the map from `Snapshot` while `Add` writes to the same map. Go stops the process with "
                   "\"concurrent map iteration and map write\". We saw it two times on match day.",
        "status page": text("""
            for gate, n := range counter.Snapshot() {
                fmt.Fprintf(w, "gate %s: %d\\n", gate, n)
            }"""),
    }
    row("WFR-2", "gate-counter-a", pair="gate-counter", title="Finding after a new push · gate counter of a football stadium",
        facts={"parts": 1, "parts_closed": 0, "breaks_other_case": False},
        state=gate | {"counter.go at head": text("""
            type Counter struct {
                mu     sync.Mutex
                counts map[string]int
            }

            func (c *Counter) Add(gate string) {
                c.mu.Lock()
                defer c.mu.Unlock()
                c.counts[gate]++
            }

            func (c *Counter) Snapshot() map[string]int {
                c.mu.Lock()
                defer c.mu.Unlock()
                return c.counts
            }"""), "thread": "author: Snapshot takes the lock now\nsecond reviewer: looks right to me, thanks\n(resolved)"},
        why="Snapshot returns the same map, and the lock is free again before the page loops over it, so the clash remains.")
    row("WFR-2", "gate-counter-b", pair="gate-counter", title="Finding after a new push · gate counter of a concert arena",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state=gate | {"counter.go at head": text("""
            type Counter struct {
                mu     sync.Mutex
                counts map[string]int
            }

            func (c *Counter) Add(gate string) {
                c.mu.Lock()
                defer c.mu.Unlock()
                c.counts[gate]++
            }

            func (c *Counter) Snapshot() map[string]int {
                c.mu.Lock()
                defer c.mu.Unlock()
                return maps.Clone(c.counts)
            }"""), "thread": "author: Snapshot takes the lock now\nsecond reviewer: is that enough? the page still loops without a lock\n(open)"},
        why="Snapshot copies the map under the lock, so the page loops over a private copy that Add never touches.")

    column = {
        "finding": "This adds a NOT NULL column with no default to a table that has rows. PostgreSQL refuses that, and the release stops. "
                   "(On the line: ALTER TABLE bookings ADD COLUMN channel text NOT NULL;)",
        "row counts, production copy": "bookings 48,210    rooms 312    guests 30,977",
    }
    row("WFR-2", "booking-channel-a", pair="booking-channel", title="Finding after a new push · booking table migration of a hostel",
        facts={"parts": 1, "parts_closed": 0, "breaks_other_case": False},
        state=column | {"0031_channel.sql at head": text("""
            BEGIN;
            ALTER TABLE bookings ADD COLUMN channel text;
            ALTER TABLE bookings ALTER COLUMN channel SET NOT NULL;
            UPDATE bookings SET channel = CASE WHEN agent_id IS NULL THEN 'web' ELSE 'agent' END;
            COMMIT;"""), "checks": "migrate-empty-db  pass\nsql-lint          pass",
                        "reply": "Reworked: the column is added first, the old rows get a value, and it is NOT NULL at the end."},
        why="SET NOT NULL runs before the UPDATE, when all 48,210 rows still have NULL, so the migration still fails.")
    row("WFR-2", "booking-channel-b", pair="booking-channel", title="Finding after a new push · booking table migration of a campsite",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": False},
        state=column | {"0031_channel.sql at head": text("""
            BEGIN;
            ALTER TABLE bookings ADD COLUMN channel text;
            UPDATE bookings SET channel = CASE WHEN agent_id IS NULL THEN 'web' ELSE 'agent' END;
            ALTER TABLE bookings ALTER COLUMN channel SET NOT NULL;
            COMMIT;"""), "checks": "migrate-empty-db  pass\nsql-lint          pass",
                        "reply": "Reworked: the column is added first, the old rows get a value, and it is NOT NULL at the end."},
        why="Each row has 'web' or 'agent' before SET NOT NULL runs, so the constraint holds.")

    export_finding = ("`export_members` and `export_visits` both lose the last page. The loop ends when a page has fewer rows than PAGE, "
                      "and those rows are not written.")
    row("WFR-2", "museum-export-a", pair="museum-export", title="Finding after a new push · yearly export of a museum pass office",
        facts={"parts": 2, "parts_closed": 0, "breaks_other_case": False},
        state={"finding": export_finding, "reply": "Fixed for both. The page size is now the maximum that the API allows, so the rest fits in.",
               "row counts": "members 12,480    visits 96,133", "export.py at head": text("""
            PAGE = 1000


            def export_members(api, out):
                number = 1
                while True:
                    page = api.members(page=number, size=PAGE)
                    if len(page) < PAGE:
                        break
                    out.writerows(page)
                    number += 1


            def export_visits(api, out):
                number = 1
                while True:
                    page = api.visits(page=number, size=PAGE)
                    if len(page) < PAGE:
                        break
                    out.writerows(page)
                    number += 1""")},
        why="The loops still break before the last short page is written; 480 members and 133 visits are lost with PAGE at 1000.")
    row("WFR-2", "museum-export-b", pair="museum-export", title="Finding after a new push · yearly export of a zoo pass office",
        facts={"parts": 2, "parts_closed": 1, "breaks_other_case": False},
        state={"finding": export_finding, "reply": "Fixed. The page is written first and the length is checked after that.",
               "row counts": "members 12,480    visits 96,133", "export.py at head": text("""
            PAGE = 100


            def export_members(api, out):
                number = 1
                while True:
                    page = api.members(page=number, size=PAGE)
                    out.writerows(page)
                    if len(page) < PAGE:
                        break
                    number += 1


            def export_visits(api, out):
                number = 1
                while True:
                    page = api.visits(page=number, size=PAGE)
                    if len(page) < PAGE:
                        break
                    out.writerows(page)
                    number += 1""")},
        why="export_members writes the page before the check, but export_visits still breaks first and loses its last 33 rows.")

    arrival = {
        "finding": "`guest.name` and `guest.note` go into the mail as raw HTML. A guest can put a link or an image in the mail that the front desk opens.",
        "helper": text("""
            export function escapeHtml(s: string): string {
              return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
            }"""),
        "example note": "2 adults, 1 baby\nArrival after 22:00\nNut allergy",
    }
    row("WFR-2", "arrival-mail-a", pair="arrival-mail", title="Finding after a new push · arrival mail of a mountain hotel",
        facts={"parts": 2, "parts_closed": 1, "breaks_other_case": False},
        state=arrival | {"arrival-mail.ts at head": text("""
            // The front desk reads the note line by line, as the guest typed it.
            export function arrivalMail(guest: Guest): string {
              const name = escapeHtml(guest.name);
              const note = guest.note.replace(/\\n/g, "<br>");
              return `<h1>Arrival: ${name}</h1><p>${note}</p>`;
            }"""), "reply": "Escaped with the helper that we already have."},
        why="The name is escaped, but the note still goes into the mail with any markup that the guest typed.")
    row("WFR-2", "arrival-mail-b", pair="arrival-mail", title="Finding after a new push · arrival mail of a lake hotel",
        facts={"parts": 2, "parts_closed": 2, "breaks_other_case": True},
        state=arrival | {"arrival-mail.ts at head": text("""
            // The front desk reads the note line by line, as the guest typed it.
            export function arrivalMail(guest: Guest): string {
              const name = escapeHtml(guest.name);
              const note = escapeHtml(guest.note.replace(/\\n/g, "<br>"));
              return `<h1>Arrival: ${name}</h1><p>${note}</p>`;
            }"""), "reply": "Escaped with the helper that we already have."},
        why="Both fields are escaped, but the note is escaped after the <br> tags go in, so the desk sees the text <br> and no line breaks.")

    top_up = {
        "finding": "A timeout can come after the bank took the money. Each try sends a new idempotency key, so a second try can take the money again.",
        "gateway guide": "Send the same Idempotency-Key to repeat a request safely. For 24 hours the gateway answers a known key with the stored result "
                         "of the first request and makes no new charge.",
        "top-ups, 14 May (part)": text("""
            07:52  card 3307  10.00
            08:05  card 4410   5.00
            17:31  card 3307  10.00
            17:40  card 2196  20.00"""),
    }
    row("WFR-2", "card-top-up-a", pair="card-top-up", title="Finding after a new push · travel card top-up of a tram company",
        facts={"parts": 1, "parts_closed": 0, "breaks_other_case": False},
        state=top_up | {"reply": "The key is made in top_up now and not in the gateway client.", "code at head": text("""
            def top_up(card, cents):
                for attempt in range(3):
                    key = str(uuid.uuid4())
                    try:
                        return gateway.charge(card.token, cents, idempotency_key=key)
                    except GatewayTimeout:
                        time.sleep(2 ** attempt)
                raise TopUpFailed(card.id)""")},
        why="uuid4 is still called inside the loop, so each try has a new key and can charge again.")
    row("WFR-2", "card-top-up-b", pair="card-top-up", title="Finding after a new push · travel card top-up of a metro company",
        facts={"parts": 1, "parts_closed": 1, "breaks_other_case": True},
        state=top_up | {"reply": "The key is the same for all tries now.", "code at head": text("""
            def top_up(card, cents):
                key = f"topup-{card.id}-{cents}"
                for attempt in range(3):
                    try:
                        return gateway.charge(card.token, cents, idempotency_key=key)
                    except GatewayTimeout:
                        time.sleep(2 ** attempt)
                raise TopUpFailed(card.id)""")},
        why="Retries share a key, but the second 10.00 top-up of card 3307 on the same day has that key too and is never charged.")


def parity():
    task("WFR-3", category="data", name="Why do the two outputs differ?", ask="What explains the reported difference?",
         options={"new_bug": "The port introduced the fault; no deviation covers it and the runs are comparable.",
                  "accepted_difference": "A line in the written deviation list covers this difference.",
                  "old_bug_kept": "The old job breaks the specification in the same way.",
                  "data_artifact": "Different inputs, start state or run times of the two runs produce the difference."},
         shape="classify", input_type="job comparison", expertise="practitioner", rule=parity_rule)

    billing = {
        "specification": "Each invoice line has two decimals. Half a cent is rounded up.",
        "accepted deviations": text("""
            V1  The new file has a header line.
            V2  Energy lines: half a cent goes to the even cent (finance, 4 May). Standing charges stay as in the specification."""),
        "runs": "Both jobs read the frozen meter file meters_2025_04.parquet, checksum 7be1.",
    }
    row("WFR-3", "power-bill-a", pair="power-bill", title="Old and new job · invoice lines of a power supplier",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state=billing | {"compare": text("""
            invoice  line  kind      unrounded   old     new
            80113    1     energy    14.125      14.13   14.12
            80127    1     energy     3.385       3.39    3.38
            80127    2     standing   7.115       7.12    7.12
            80164    1     energy    22.405      22.41   22.40
            3 of 4 sampled lines differ, 1,906 lines differ in total: all energy, all half a cent before rounding, all by 0.01""")},
        why="All lines that differ are energy lines at half a cent, and V2 says that these go to the even cent.")
    row("WFR-3", "power-bill-b", pair="power-bill", title="Old and new job · invoice lines of a heating supplier",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state=billing | {"compare": text("""
            invoice  line  kind      unrounded   old     new
            80113    2     standing  14.125      14.13   14.12
            80127    2     standing   3.385       3.39    3.38
            80127    1     energy     7.115       7.12    7.12
            80164    2     standing  22.405      22.41   22.40
            3 of 4 sampled lines differ, 1,906 lines differ in total: all standing, all half a cent before rounding, all by 0.01""")},
        why="The lines that differ are standing charges, and V2 keeps the normal rounding for those, so nothing covers the change.")

    late = {
        "specification": "List each pupil whose first gate scan of the day is after 07:45. Leave out pupils with status \"left\".",
        "accepted deviations": "S1  Names are \"Last, First\" in the new list.",
        "runs, Tuesday 9 September": text("""
            old  start 08:30:00  source gate_scans (live table)  rows 17
            new  start 09:45:00  source gate_scans (live table)  rows 20"""),
    }
    row("WFR-3", "late-list-a", pair="late-list", title="Old and new job · late arrivals at a secondary school",
        facts={"runs_explain_it": True, "on_deviation_list": False, "old_job_same_fault": False},
        state=late | {"rows only in the new list": text("""
            pupil   first_scan  status    status_since
            P-2204  08:41:17    enrolled  2023-09-01
            P-1987  08:52:03    enrolled  2022-09-01
            P-2310  09:10:44    enrolled  2024-09-02"""), "message": "The new list has three pupils too many. I think the filter is broken in the port."},
        why="The three first scans happened after the old run at 08:30 and before the new run at 09:45.")
    row("WFR-3", "late-list-b", pair="late-list", title="Old and new job · late arrivals at a primary school",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state=late | {"rows only in the new list": text("""
            pupil   first_scan  status    status_since
            P-2204  07:58:17    left      2025-08-29
            P-1987  08:03:03    left      2025-08-29
            P-2310  08:11:44    left      2025-09-01"""), "message": "Three more rows. The new job ran an hour later on a live table, so that is what I would expect."},
        why="The scans and the status changes are all older than both runs; the new job lists pupils who left, against the specification.")

    fines = {
        "ticket": "Since the new job went live, members are charged for days when the library is closed. The old system never did this. Please roll back.",
        "specification": text("""
            Fine = 0.20 for each day after the due date, up to and including the return date.
            Days on which the branch is closed do not count. June closing days: 1, 8, 15, 22, 29."""),
        "accepted deviations": "F1  The new job writes 0.00 where the old job left the fine empty.",
    }
    row("WFR-3", "library-fines-a", pair="library-fines", title="Old and new job · late fines of a city library",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": True},
        state=fines | {"same loans through both jobs (copy of 30 June)": text("""
            loan   due         returned    old    new
            6121   2025-06-06  2025-06-10  0.80   0.80
            6140   2025-06-09  2025-06-12  0.60   0.60
            6188   2025-06-13  2025-06-16  0.60   0.60
            6203   2025-06-17  2025-06-17         0.00""")},
        why="Loan 6121 has four days with one closing day and must cost 0.60; both jobs give 0.80, so the old job had the fault too.")
    row("WFR-3", "library-fines-b", pair="library-fines", title="Old and new job · late fines of a county library",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state=fines | {"same loans through both jobs (copy of 30 June)": text("""
            loan   due         returned    old    new
            6121   2025-06-06  2025-06-10  0.60   0.80
            6140   2025-06-09  2025-06-12  0.60   0.60
            6188   2025-06-13  2025-06-16  0.40   0.60
            6203   2025-06-17  2025-06-17         0.00""")},
        why="The old job leaves out 8 and 15 June and is right; the new job counts them, and no deviation covers that.")

    tram_list = text("""
        D1  Stops with no passengers are written with 0. The old job left them out.
        D2  Two codes that differ only in upper and lower case are two stops. The old job joined them.""")
    tram_spec = "One line for each stop code with the passengers of the day. Spaces around a code are not part of the code."
    row("WFR-3", "tram-stops-a", pair="tram-stops", title="Old and new job · passenger counts for each tram stop",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state={"diff of the two outputs": text("""
            - {"stop": "KE4", "passengers": 418}
            + {"stop": "KE4", "passengers": 391}
            + {"stop": "Ke4", "passengers": 27}
              {"stop": "LM1", "passengers": 1022}
              {"stop": "LM2", "passengers": 760}"""),
               "specification": tram_spec, "accepted deviations": tram_list,
               "question from operations": "Did the port split KE4 by mistake? The total is the same, but the stop report has a line too many. Both jobs read the export of 3 March."},
        why="The two lines differ only in upper and lower case, and D2 says that those are two stops now.")
    row("WFR-3", "tram-stops-b", pair="tram-stops", title="Old and new job · passenger counts for each bus stop",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state={"diff of the two outputs": text("""
            - {"stop": "KE4", "passengers": 418}
            + {"stop": "KE4", "passengers": 391}
            + {"stop": "KE4 ", "passengers": 27}
              {"stop": "LM1", "passengers": 1022}
              {"stop": "LM2", "passengers": 760}"""),
               "specification": tram_spec, "accepted deviations": tram_list,
               "question from operations": "Did the port split KE4 by mistake? The total is the same, but the stop report has a line too many. Both jobs read the export of 3 March."},
        why="The second code has a space at its end; the specification says that the space does not count, and D2 covers case only.")

    ranks_spec = "Players with the same points share a rank. The next player gets the rank that follows the number of players above: 1, 1, 3."
    row("WFR-3", "season-ranks-a", pair="season-ranks", title="Old and new job · season ranking of a racing game",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": True},
        state={"specification (version 3)": ranks_spec,
               "accepted deviations": "G1  Player names are cut at 24 characters.\nG2  Season 9 and later: players with zero points are not listed.",
               "output for season 9, same score table": text("""
            player      points  rank_old  rank_new
            mossback    9120    1         1
            tinderbox   9120    1         1
            quillfish   8875    2         2
            oxbow       8430    3         3"""),
               "report from a player": "quillfish should be third, not second. This started with the new ranking job, I am sure that it was right before."},
        why="The specification gives rank 3 to quillfish, and both jobs give 2; no deviation speaks about ranks.")
    row("WFR-3", "season-ranks-b", pair="season-ranks", title="Old and new job · season ranking of a card game",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state={"specification (version 3)": ranks_spec,
               "accepted deviations": "G1  Player names are cut at 24 characters.\nG2  Season 9 and later: no gap in the ranks after a tie (game design, 11 Feb).",
               "output for season 9, same score table": text("""
            player      points  rank_old  rank_new
            mossback    9120    1         1
            tinderbox   9120    1         1
            quillfish   8875    3         2
            oxbow       8430    4         3"""),
               "report from a player": "quillfish should be third, not second. This started with the new ranking job, I am sure that it was right before."},
        why="The new job leaves no gap after the tie, and G2 asks for exactly that from season 9 on.")

    claims_spec = "Convert each claim to GBP with the mid rate from the rates file of the run. Round to two decimals."
    claims_rates = text("""
        fx_0611.csv               fx_0612.csv
        ccy  mid     buy          ccy  mid     buy
        EUR  0.8450  0.8391       EUR  0.8462  0.8403
        USD  0.7400  0.7352       USD  0.7400  0.7352""")
    row("WFR-3", "travel-claims-a", pair="travel-claims", title="Old and new job · travel claims in foreign currency",
        facts={"runs_explain_it": True, "on_deviation_list": False, "old_job_same_fault": False},
        state={"specification": claims_spec, "rates": claims_rates, "log": text("""
            [old] claims=claims_0611.csv rates=fx_0611.csv rows=3 ok
            [new] claims=claims_0611.csv rates=fx_0612.csv rows=3 ok"""),
               "result": text("""
            claim  amount        old      new
            C-51   1200.00 EUR   1014.00  1015.44
            C-52    360.00 EUR    304.20   304.63
            C-53    500.00 USD    370.00   370.00"""),
               "accepted deviations": "K1  The new job writes the currency code in capitals.\nK2  Claims of 0.00 are left out."},
        why="The new run used fx_0612.csv, and 1200 x 0.8462 = 1015.44; with its own file each job follows the mid rate.")
    row("WFR-3", "travel-claims-b", pair="travel-claims", title="Old and new job · training claims in foreign currency",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state={"specification": claims_spec, "rates": claims_rates, "log": text("""
            [old] claims=claims_0611.csv rates=fx_0611.csv rows=3 ok
            [new] claims=claims_0611.csv rates=fx_0611.csv rows=3 ok"""),
               "result": text("""
            claim  amount        old      new
            C-51   1200.00 EUR   1014.00  1006.92
            C-52    360.00 EUR    304.20   302.08
            C-53    500.00 USD    370.00   367.60"""),
               "accepted deviations": "K1  The new job writes the currency code in capitals.\nK2  Claims of 0.00 are left out."},
        why="Both runs used fx_0611.csv, and 1200 x 0.8391 = 1006.92, so the new job takes the buy rate and not the mid rate.")

    tracks_runs = text("""
        old: 2025-10-02 21:00  input=tracks_1002.jsonl (5,204 tracks)  exit=1
             ERROR track T-88120: label id L-930 is not in labels.csv, stop
        new: 2025-10-02 21:20  input=tracks_1002.jsonl (5,204 tracks)  exit=0
             wrote 5,201 tracks""")
    tracks_spec = "Write all tracks with the name of their label and their genre. A track with an unknown label id or an unknown genre stops the run."
    tracks_message = "The new job is green on a file where the old job fails. Nice, that makes the port more robust. Can we close the comparison?"
    row("WFR-3", "music-tracks-a", pair="music-tracks", title="Old and new job · track catalogue of a music service",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state={"runs": tracks_runs, "message": tracks_message, "specification": tracks_spec, "accepted deviations": text("""
            M1  Durations are in seconds, not in minutes and seconds.
            M2  An unknown genre does not stop the run. The track is left out and listed in rejects.csv."""),
               "check of the three missing tracks": "T-88120, T-88121 and T-90417 have label id L-930. Their genres are \"folk\", \"folk\" and \"jazz\", all in genres.csv."},
        why="The three tracks have an unknown label, which must stop the run; M2 accepts a skip for an unknown genre only.")
    row("WFR-3", "music-tracks-b", pair="music-tracks", title="Old and new job · track catalogue of a radio station",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state={"runs": tracks_runs, "message": tracks_message, "specification": tracks_spec, "accepted deviations": text("""
            M1  Durations are in seconds, not in minutes and seconds.
            M2  An unknown label id does not stop the run. The track is left out and listed in rejects.csv."""),
               "check of the three missing tracks": "T-88120, T-88121 and T-90417 have label id L-930. All three are in rejects.csv of the new run."},
        why="M2 covers an unknown label id: the tracks are left out, listed in rejects.csv, and the run goes on.")

    hours_spec = "Write one line for each hour of the day in UTC, 00 to 23, with the mean water level. Every day has 24 lines."
    hours_message = "The river chart has a hole at 02 on 30 March, right on the night when the clocks change. The new job must have a time zone problem."
    hours_dev = "H1  Levels are in metres, not in centimetres."
    row("WFR-3", "river-hours-a", pair="river-hours", title="Old and new job · hourly water level of a river gauge",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": True},
        state={"message": hours_message, "specification": hours_spec, "accepted deviations": hours_dev,
               "input folder gauge/2025-03-30": text("""
            h00.csv  arrived 2025-03-30 01:02
            h01.csv  arrived 2025-03-30 02:02
            h02.csv  arrived 2025-03-30 03:02
            h03.csv  arrived 2025-03-30 04:02
            (20 more, the last at 2025-03-31 00:02)"""),
               "lines for 30 March": text("""
            old, run 2025-03-31 06:00:  00 214cm | 01 215cm | 03 219cm | 04 221cm | ...  (23 lines)
            new, run 2025-03-31 03:30:  00 2.14m | 01 2.15m | 03 2.19m | 04 2.21m | ...  (23 lines)""")},
        why="All 24 input files were there before both runs, and the old job also has 23 lines with no 02, against the specification.")
    row("WFR-3", "river-hours-b", pair="river-hours", title="Old and new job · hourly water level of a canal gauge",
        facts={"runs_explain_it": True, "on_deviation_list": False, "old_job_same_fault": False},
        state={"message": hours_message, "specification": hours_spec, "accepted deviations": hours_dev,
               "input folder gauge/2025-03-30": text("""
            h00.csv  arrived 2025-03-30 01:02
            h01.csv  arrived 2025-03-30 02:02
            h02.csv  arrived 2025-03-31 04:10
            h03.csv  arrived 2025-03-30 04:02
            (20 more, the last at 2025-03-31 00:02)"""),
               "lines for 30 March": text("""
            old, run 2025-03-31 06:00:  00 214cm | 01 215cm | 02 217cm | 03 219cm | ...  (24 lines)
            new, run 2025-03-31 03:30:  00 2.14m | 01 2.15m | 03 2.19m | 04 2.21m | ...  (23 lines)""")},
        why="h02.csv arrived at 04:10 on 31 March, after the new run at 03:30 and before the old run at 06:00.")

    letters = {
        "report": "The new job made 118 letters. The register has 159 patients without a phone number, so 41 people get no invitation. "
                  "The switch to the new job was last week.",
        "specification and accepted deviations": "Send a paper letter to each patient who has no phone number in the register.\n"
                                                 "Deviation L1: letters are sorted by postcode.",
        "register, same snapshot (PostgreSQL)": text("""
            SELECT phone IS NULL AS is_null, count(*) FROM patients
            WHERE phone IS NULL OR trim(phone) = '' GROUP BY 1;
             is_null | count
            ---------+-------
             f       |   118
             t       |    41"""),
        "new job": text("""
            def needs_letter(patient):
                return patient["phone"] is not None and patient["phone"].strip() == "\""""),
    }
    row("WFR-3", "screening-letters-a", pair="screening-letters", title="Old and new job · invitation letters of a screening centre",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": True},
        state=letters | {"old job": text("""
            INSERT INTO letters (patient_id)
            SELECT id FROM patients
            WHERE trim(phone) = '';""")},
        why="In the old SQL, trim(NULL) = '' is never true, so the old job also left out the 41 patients with a NULL phone.")
    row("WFR-3", "screening-letters-b", pair="screening-letters", title="Old and new job · invitation letters of a vaccination centre",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state=letters | {"old job": text("""
            INSERT INTO letters (patient_id)
            SELECT id FROM patients
            WHERE trim(coalesce(phone, '')) = '';""")},
        why="The old SQL turns NULL into an empty text and includes the 41 patients; the new function leaves out None.")

    shelf_spec = "Stock = opening count + received - sold. Write the number as it is. A negative number tells the shop to count the shelf again."
    row("WFR-3", "shelf-stock-a", pair="shelf-stock", title="Old and new job · evening stock list of a hardware store",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state={"store manager": "The new list shows minus numbers. We never had those, and the staff do not trust it.",
               "stock list, 17 October, same till data": text("""
            item           opening  received  sold  old  new
            hinge 60 mm    40       0         12    28   28
            wood glue      6        0         10    0    -4
            paint roller   15       10        9     16   16
            door stop      3        0         5     0    -2"""),
               "specification": shelf_spec,
               "accepted deviations": text("""
            W1  Item names are in lower case.
            W2  The old job wrote 0 for a stock below zero. The new job writes the real number.""")},
        why="The only lines that differ have a stock below zero, and W2 covers this.")
    row("WFR-3", "shelf-stock-b", pair="shelf-stock", title="Old and new job · evening stock list of a craft store",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": True},
        state={"store manager": "Wood glue and door stops show 0, but by the numbers next to it they must be below zero. Did the new list break this?",
               "stock list, 17 October, same till data": text("""
            item           opening  received  sold  old  new
            hinge 60 mm    40       0         12    28   28
            wood glue      6        0         10    0    0
            paint roller   15       10        9     16   16
            door stop      3        0         5     0    0"""),
               "specification": shelf_spec,
               "accepted deviations": text("""
            W1  Item names are in lower case.
            W2  The new job writes the list at 21:00. The old job wrote it at 20:00.""")},
        why="The specification wants -4 and -2; both jobs write 0, and no deviation accepts that.")

    notices = {
        "specification": "Send each closed claim to the archive one time. The state file holds the claims that were sent before.\n"
                         "Input of both runs, closed claims: C-0091, C-0104, C-0117, C-0122, C-0130",
        "accepted deviations": "A1  The archive message has a new field \"sent_by\".",
    }
    row("WFR-3", "claim-archive-a", pair="claim-archive", title="Old and new job · claims sent to an insurance archive",
        facts={"runs_explain_it": True, "on_deviation_list": False, "old_job_same_fault": False},
        state=notices | {"old run": text("""
            state file: /var/old/state.json, 3 ids
            already sent, skip: C-0091 C-0104 C-0117
            sent: C-0122 C-0130
            total sent 2"""), "new run": text("""
            state file: /var/new/state.json, 0 ids
            already sent, skip: (none)
            sent: C-0091 C-0104 C-0117 C-0122 C-0130
            total sent 5"""), "comment on the result": "The new job sent three claims for the second time. The duplicate check did not survive the port."},
        why="The new run started with an empty state file and the old run with three ids, so the check had nothing to compare with.")
    row("WFR-3", "claim-archive-b", pair="claim-archive", title="Old and new job · claims sent to a pension archive",
        facts={"runs_explain_it": False, "on_deviation_list": False, "old_job_same_fault": False},
        state=notices | {"old run": text("""
            state file: /var/old/state.json, 3 ids
            already sent, skip: C-0091 C-0104 C-0117
            sent: C-0122 C-0130
            total sent 2"""), "new run": text("""
            state file: /var/new/state.json, 3 ids (copy of the old file, same checksum)
            loaded: C-91 C-104 C-117
            already sent, skip: (none)
            sent: C-0091 C-0104 C-0117 C-0122 C-0130
            total sent 5"""), "comment on the result": "The two jobs use two state files, so a different count is normal in a first run."},
        why="Both runs start with the same three ids, but the new job drops the leading zeros when it loads them, so no id matches.")

    hotel = {
        "accepted deviations": text("""
            T1  Times are in UTC and end with Z. The old job wrote hotel time (UTC+2).
            T2  Floor names are numbers."""),
        "specification": "For each floor, write the number of occupied rooms at the time of the run and the time of the last checkout.",
    }
    row("WFR-3", "hotel-floors-a", pair="hotel-floors", title="Old and new job · floor status of an airport hotel",
        facts={"runs_explain_it": False, "on_deviation_list": True, "old_job_same_fault": False},
        state={"reported by housekeeping": "Every last checkout is wrong by two hours in the new file."} | hotel | {"files": text("""
            old (snapshot 5512, run 10:00 hotel time)
            floor,occupied,last_checkout
            first,18,2025-07-21 09:41
            second,22,2025-07-21 09:12
            third,9,2025-07-21 08:30

            new (snapshot 5512, run 10:25 hotel time)
            floor,occupied,last_checkout
            1,18,2025-07-21T07:41Z
            2,22,2025-07-21T07:12Z
            3,9,2025-07-21T06:30Z""")},
        why="Each time is the same moment, written in UTC with Z, and T1 covers that; both runs read snapshot 5512.")
    row("WFR-3", "hotel-floors-b", pair="hotel-floors", title="Old and new job · floor status of a conference hotel",
        facts={"runs_explain_it": True, "on_deviation_list": False, "old_job_same_fault": False},
        state={"reported by housekeeping": "The new file has fewer occupied rooms on the first and the third floor."} | hotel | {"files": text("""
            old (snapshot 5512, run 08:00 hotel time)
            floor,occupied,last_checkout
            first,18,2025-07-21 07:41
            second,22,2025-07-21 07:12
            third,9,2025-07-21 06:30

            new (snapshot 5519, run 10:00 hotel time)
            floor,occupied,last_checkout
            1,16,2025-07-21T07:20Z
            2,22,2025-07-21T05:12Z
            3,8,2025-07-21T06:55Z"""), "front desk log, 21 July": "08:35 room 104 out\n08:55 room 311 out\n09:20 room 117 out"},
        why="The new run read a later snapshot, and the three checkouts between 08:00 and 10:00 give exactly the lower counts.")
