"""findings: how serious a true finding is, when to fix it, and how deep the review of a change must be.

The state shows code and how it runs. The answer follows from what the code can do in production, not from the words of a reviewer.
"""
from textwrap import dedent

from . import row, task


def text(block):
    return dedent(block).strip("\n")


def severity_rule(facts):
    if not facts["reachable"]:
        return "none"
    if facts["effect"] in ("data_loss", "exposure", "service_down"):
        return "critical"
    return "major" if facts["effect"] == "wrong_result" else "minor"


def disposition_rule(facts):
    if not facts["true_at_head"] or facts["accepted_by_team"]:
        return "no_action"
    if not facts["right_behaviour_known"]:
        return "ask_owner"
    if (facts["from_this_change"] and facts["affects_behaviour"]) or facts["fixed_forever_by_merge"]:
        return "fix_now"
    return "follow_up"


def depth_rule(facts):
    if facts["behaviour_changes"] and facts["sensitive"]:
        return "deep"
    if facts["no_effect_or_proven_generated"]:
        return "skip"
    return "standard" if facts["behaviour_changes"] else "light"


def hits(effect, reachable=True):
    return {"reachable": reachable, "effect": effect}


def finding(true=True, accepted=False, known=True, new=True, behaviour=True, forever=False):
    return {"true_at_head": true, "accepted_by_team": accepted, "right_behaviour_known": known,
            "from_this_change": new, "affects_behaviour": behaviour, "fixed_forever_by_merge": forever}


def change(behaviour, sensitive=False, inert=False):
    return {"behaviour_changes": behaviour, "sensitive": sensitive, "no_effect_or_proven_generated": inert}


def pair(task_id, name, shared, first, second):
    """Two rows that share `shared`. Each side is (key, title, facts, state, why)."""
    for key, title, facts, state, why in (first, second):
        row(task_id, f"{name}-{key}", pair=name, title=title, facts=facts, state=shared | state, why=why)


def define():
    severity()
    disposition()
    depth()


def severity():
    task("WFR-4", category="engineering", name="How serious is this finding?", ask="How serious is this finding?",
         options={"critical": "Stored data is lost for good, someone gets data or access without the right, or the service stops for all.",
                  "major": "A user or a job gets a wrong result or a failure that does not correct itself.",
                  "minor": "The effect is slower work, noise, or a wrong result or failure that corrects itself.",
                  "none": "The fault has no effect in production today."},
         shape="classify", input_type="review finding and code", expertise="practitioner", rule=severity_rule)

    pair("WFR-4", "cursor-page", {
        "finding": "nit: `>=` in the cursor query returns the last row of a page again on the next page.",
        "query": "SELECT * FROM readings\nWHERE station = $1 AND taken_at < $4 AND (taken_at, id) >= ($2, $3)\nORDER BY taken_at, id LIMIT 500\n-- a station has about 4,300 readings in a month"},
        ("sum", "Cursor query · rain station export, monthly total", hits("wrong_result"), {"caller": text("""
            // exporter.ts, the only caller
            for await (const page of pages(station, month)) {
              for (const r of page) total += r.litres;
            }
            await report.write(station, month, total);""")},
         "The caller adds each row to a total, so the repeated row makes the monthly report too high."),
        ("upsert", "Cursor query · rain station copy job", hits("waste"), {"caller": text("""
            // copier.ts, the only caller
            for await (const page of pages(station, month)) {
              await target.query(
                "INSERT INTO readings_copy SELECT * FROM jsonb_populate_recordset(null::readings, $1) ON CONFLICT (id) DO NOTHING", [JSON.stringify(page)]);
            }
            // pages() stops when a page has fewer than 500 rows
            // job log for March: 4,327 rows sent, 4,319 inserted, 8 skipped because the id exists""")},
         "The insert ignores an id that exists, so one repeated row for each page costs only a little work."))

    pair("WFR-4", "tenant-filter", {
        "finding": "`list_invoices` has no `org_id` filter. Any caller gets the invoices of every organisation.",
        "repository.py": text("""
            def list_invoices(session, status):
                return session.scalars(select(Invoice).where(Invoice.status == status)).all()""")},
        ("route", "Invoice list · clinic billing, web route", hits("exposure"), {"callers": text("""
            $ grep -rn "list_invoices(" app/
            app/api/invoices.py:31:    rows = list_invoices(session, status)
            app/api/invoices.py:32:    return [InvoiceOut.model_validate(r) for r in rows]
            # router: dependencies=[Depends(require_login)]

            $ psql -c "\\d+ invoices" | grep -i policy
            (no output)""")},
         "A logged-in user of one organisation gets the invoices of all organisations, and the table has no row policy."),
        ("no-caller", "Invoice list · clinic billing, helper module", hits("exposure", reachable=False), {"callers": text("""
            $ grep -rn "list_invoices" app/ jobs/ scripts/ tests/
            app/db/repository.py:88:def list_invoices(session, status):
            $ grep -rn "list_open_invoices(" app/api/
            app/api/invoices.py:31:    rows = list_open_invoices(session, org_id=user.org_id)
            $ grep -rn "getattr(repository" app/ jobs/
            (no output)""")},
         "Nothing calls the function; the route uses another one that takes the organisation of the user."))

    pair("WFR-4", "retry-storm", {
        "finding": "The consumer does not back off. On a failed message it calls `d.Nack(false, true)` at once, so a bad message turns in a loop.",
        "consumer.go": text("""
            for d := range deliveries {
                if err := handle(d.Body); err != nil {
                    log.Printf("handle: %v", err)
                    d.Nack(false, true)
                    continue
                }
                d.Ack(false)
            }""")},
        ("quorum", "Queue consumer · parcel events, quorum queue", hits("waste"), {"queue": text("""
            name: parcel-events   type: quorum
            x-delivery-limit: 5   x-dead-letter-exchange: parcel-dlx
            parcel-dlx sends each dead letter back to parcel-events after 10 minutes, without a person
            last 30 days: 212 dead letters, all processed on the next round
            consumers: 6, prefetch 20""")},
         "The queue moves the message away when it passes the delivery limit of 5 and brings it back after 10 minutes, so the failure corrects itself."),
        ("classic", "Queue consumer · parcel events, one consumer", hits("service_down"), {"queue": text("""
            name: parcel-events   type: classic
            x-delivery-limit: not supported   x-dead-letter-exchange: (none)
            consumers: 1, x-single-active-consumer: true, prefetch 1
            last 30 days: `handle` failed for good on 3 scans; each time the count of processed scans stayed at 0 until a person took the message out by hand
            every parcel scan of all depots goes through this queue; without it no depot can take in or hand out a parcel""")},
         "One bad message goes back to the head of the only consumer for ever, so no scan of any depot is processed."))

    pair("WFR-4", "migration-lock", {
        "finding": "The index is created without CONCURRENTLY.",
        "migration": "-- 0042_orders_by_courier.sql\nCREATE INDEX orders_courier_idx ON orders (courier_id, due_at);"},
        ("large", "New index · courier orders, live table", hits("service_down"), {"table": text("""
            orders: 212 million rows, 71 GB
            migrations run in the deploy, with the application serving traffic
            staging copy of the same size: CREATE INDEX took 11 min 40 s
            each page of the shop writes to orders (basket is stored there)
            lock_timeout = 0""")},
         "The plain build blocks writes for about 11 minutes, and each page of the shop needs to write to this table."),
        ("new-table", "New index · courier orders, table from migration 0041", hits("service_down", reachable=False), {"table": text("""
            orders is created in 0041 of this same release; the old table is orders_v1
            0041 and 0042 run in one job before the new version gets traffic
            the copy from orders_v1 is a later step, 0043
            rows at the time of 0042: 0""")},
         "The table is empty and has no traffic when the index is built, so the lock blocks nobody."))

    pair("WFR-4", "float-money", {
        "finding": "Amounts are added as floats. 0.1 + 0.2 is not 0.3.",
        "code": "total = sum(float(line[\"amount\"]) for line in lines)"},
        ("log", "Amount total · charity shop, log line", hits("waste"), {"use": text("""
            # till.py, the only use of `total`
            log.info("till total %s EUR", total)
            # log, 14 Oct: "till total 23.299999999999997 EUR"
            # the cashier screen and the bank get ledger.close_day(), which uses Decimal""")},
         "The inexact number is seen only as noise in a log line; the screen and the bank get the Decimal amount."),
        ("compare", "Amount total · charity shop, end of day", hits("wrong_result"), {"use": text("""
            # close.py
            if total != float(terminal.total):
                raise DayNotBalanced(total, terminal.total)
            # 14 Oct: lines 0.10, 0.20 -> total 0.30000000000000004, terminal 0.30
            # the day stays open until someone edits a line""")},
         "The exact comparison fails for correct days, and the day stays open until a person acts."))

    pair("WFR-4", "log-token", {
        "finding": "The request logger prints all headers. That includes Authorization.",
        "middleware.ts": "log.debug({ url: req.url, headers: req.headers }, \"request\");"},
        ("debug-on", "Request logging · library lending API", hits("exposure"), {"runtime": text("""
            prod.env:  LOG_LEVEL=debug        # since 3 Nov, for the slow search ticket
            pino redact: not configured
            log store: 90 days, readable for all 140 people in the engineering group
            tokens: user access tokens, valid 30 days""")},
         "Production logs at debug level, so valid user tokens are in a store that 140 people can read."),
        ("debug-off", "Request logging · library lending API, second service", hits("exposure", reachable=False), {"runtime": text("""
            prod.env:  LOG_LEVEL=info
            the level is read one time at start; there is no route or signal to change it
            staging.env: LOG_LEVEL=debug, with test users only
            grep in the log store, prod, last 90 days: "authorization" 0 results""")},
         "Production logs at info level and cannot change it at run time, so the debug line never prints there."))

    pair("WFR-4", "cache-key", {
        "finding": "The cache key has only the path.",
        "code": text("""
            def cached_page(request):
                key = f"page:{request.path}"
                if (hit := cache.get(key)) is not None:
                    return hit
                page = render(request)
                cache.set(key, page, timeout=None)
                return page""")},
        ("language", "Page cache · museum site in five languages", hits("wrong_result"), {"render": text("""
            def render(request):
                lang = request.headers.get("Accept-Language", "en")[:2]
                return templates[lang].render(show=shows.for_path(request.path))
            # same path for all languages, no Vary header, pages are public""")},
         "Each later visitor gets the page in the language of the first visitor, with no end; the content is public, so nothing leaks."),
        ("account", "Page cache · museum site, member pages", hits("exposure"), {"render": text("""
            def render(request):
                lang = request.headers.get("Accept-Language", "en")[:2]
                return templates[lang].render(member=request.user, donations=request.user.donations.all())
            # urls.py: path("members/me", cached_page)""")},
         "The path /members/me is the same for all members, so one member gets the name and donations of another."))

    pair("WFR-4", "goroutine-leak", {
        "finding": "`notify` starts a goroutine that blocks for ever when nobody reads `done`. This leaks.",
        "code": text("""
            func notify(url string, done chan error) {
                go func() { done <- post(url) }()
            }""")},
        ("cli", "Webhook helper · seed catalogue command line tool", hits("waste"), {"use": text("""
            // cmd/publish/main.go, one process for each run
            for _, c := range catalogues {          // about 300
                done := make(chan error)
                notify(c.Hook, done)
                select {
                case err := <-done: report(c, err)
                case <-time.After(5 * time.Second): slow = append(slow, c)
                }
            }
            retry(slow)
            // last run: 41 slow hooks, 23 MB at the end in place of 22 MB, limit 512 MB, all 300 published""")},
         "The leaked goroutines cost some memory until the process ends, and all catalogues are published."),
        ("server", "Webhook helper · seed catalogue server", hits("service_down"), {"use": text("""
            // server/orders.go, each order calls it; the result is never read
            notify(cfg.Hook, make(chan error))

            goroutines after deploy: 09:00 1,204   12:00 48,870   15:00 97,113
            memory limit 2 GiB, 15:20 OOMKilled, all 3 replicas within 4 minutes
            15:21 to 15:29: 503 for each request""")},
         "Each order leaks a goroutine that keeps its memory, and all replicas were killed by the memory limit."))

    pair("WFR-4", "stale-count", {
        "finding": "The counter is read and written in two steps. Two requests at the same time can lose one count.",
        "code": "n = redis.get(key) or 0\nredis.set(key, int(n) + 1)"},
        ("views", "Counter · allotment blog, page views", hits("waste"), {"use": text("""
            key = f"views:{post.id}"
            shown as "popular this week", posts in three groups: < 100, 100-1000, > 1000
            a nightly job sets the exact number again from the access log""")},
         "A lost view can show a post in the lower group for one day at most, and the nightly job sets the exact number again."),
        ("seats", "Counter · allotment society, course seats", hits("wrong_result"), {"use": text("""
            key = f"booked:{course.id}"
            if int(redis.get(key) or 0) >= course.seats: return full()
            the check reads only this number; each booking is also a row in the table bookings
            course 18, 12 seats: 14 confirmations sent on Monday 19:00-19:01""")},
         "Lost counts make the number too low, so the check let 14 people book 12 seats; the rows in bookings are still right."))

    pair("WFR-4", "path-join", {
        "finding": "`os.path.join(base, name)` with a name from outside allows `../../etc/passwd`.",
        "code": text("""
            def open_attachment(name: str):
                return open(os.path.join(ATTACHMENTS, name), "rb")""")},
        ("upload", "Attachment download · tenants' association portal", hits("exposure"), {"call": text("""
            @app.get("/attachments/{name:path}")
            def download(name: str):
                return StreamingResponse(open_attachment(name))
            # container: user root, /run/secrets/db.env is mounted
            # curl .../attachments/..%2f..%2frun%2fsecrets%2fdb.env  -> 200 on staging, same image""")},
         "The name comes from the URL, and the request on staging returned a mounted secret file."),
        ("enum", "Attachment download · tenants' association, fixed forms", hits("exposure", reachable=False), {"call": text("""
            class Form(StrEnum):
                LEASE = "lease.pdf"
                NOTICE = "notice.pdf"

            @app.get("/attachments/{form}")
            def download(form: Form):          # any other value: 422
                return StreamingResponse(open_attachment(form.value))
            # the only call of open_attachment""")},
         "The route accepts only two fixed names, so a value from outside never reaches the join."))

    pair("WFR-4", "timeout-none", {
        "finding": "`requests.get(url)` has no timeout. If the server never answers, the call never returns.",
        "code": "rates = requests.get(RATES_URL).json()"},
        ("cron", "Rates call · orchard price list, hourly job", hits("waste"), {"use": text("""
            # job spec
            schedule: "5 * * * *"
            activeDeadlineSeconds: 300
            concurrencyPolicy: Forbid
            # rates change one time a day at 16:00, the shop keeps the last good list
            # 2 Nov 10:05 hung, killed 10:10; 11:05 succeeded""")},
         "The job is killed after 5 minutes, the next hour succeeds, and the shop shows the last good list until then."),
        ("batch", "Rates call · orchard price list, invoice run", hits("wrong_result"), {"use": text("""
            # invoice_run.py, started by a person on the first of the month, no deadline
            for order in orders: write_invoice(order, rates)
            # 1 Nov: hung from 08:02, seen on 3 Nov, invoices went out two days late
            # nothing starts it again""")},
         "The run stayed hung for two days with no invoice, and only a person could start it again."))

    pair("WFR-4", "sort-order", {
        "finding": "The migration list is sorted as text, so `10_` runs before `9_`.",
        "code": "for path in sorted(Path(\"migrations\").glob(\"*.sql\")):\n    run(path)"},
        ("padded", "Migration order · weather balloon log, padded names", hits("data_loss", reachable=False), {"files": text("""
            $ ls migrations | tail -4
            0008_flights.sql
            0009_sensors.sql
            0010_backfill_sensors.sql
            0011_drop_old_sensors.sql
            $ cat .github/workflows/names.yml | grep pattern
            pattern: '^[0-9]{4}_[a-z_]+\\.sql$'   # required check""")},
         "Each name has four digits and a required check keeps it so, which makes text order equal to number order."),
        ("plain", "Migration order · weather balloon log, plain names", hits("data_loss"), {"files": text("""
            $ git diff --name-only v31 v32 -- migrations     # new in this release
            migrations/10_drop_old_sensors.sql
            migrations/9_copy_sensors_to_new_table.sql
            $ psql -c "select count(*) from sensors_new"
            0        # after the release; sensors_old is gone
            last backup: 26 hours old; the balloons send about 40,000 rows a day""")},
         "The drop ran before the copy. A backup of 26 hours ago cannot bring back the rows of the last day."))


def disposition():
    task("WFR-5", category="engineering", name="When to fix this finding?", ask="What should happen with this finding?",
         options={"fix_now": "Fix it in this pull request, before the merge.",
                  "follow_up": "Merge without it, and write an issue for later.",
                  "ask_owner": "Ask the person who owns the behaviour, because nothing says which result is right.",
                  "no_action": "Close the finding; it is false now, or the team accepts this behaviour."},
         shape="classify", input_type="review finding and pull request", expertise="practitioner", rule=disposition_rule)

    pair("WFR-5", "n-plus-one", {
        "pull_request": "Show the breed on each row of the shelter's animal list",
        "finding": "[P1] The serializer reads `animal.owner.name` for each row. That is one query for each row."},
        ("old", "Query count · animal shelter list, owner name", finding(new=False), {
            "diff": text("""
                 class AnimalRow(Serializer):
                     owner = CharField(source="owner.name")
                +    breed = CharField()
                # Animal.breed is a column of the same table"""),
            "query_count": "base branch, 200 rows: 201 queries\nthis branch, 200 rows: 201 queries"},
         "The base branch makes the same 201 queries, and the new column adds none."),
        ("new", "Query count · animal shelter list, breed name", finding(), {
            "diff": text("""
                 class AnimalRow(Serializer):
                -    owner = CharField(source="owner_name")
                +    owner = CharField(source="owner.name")
                +    breed = CharField()"""),
            "query_count": "base branch, 200 rows: 1 query, 40 ms\nthis branch, 200 rows: 201 queries, 2.9 s (page limit is 3 s)"},
         "This change replaces the stored name with a lookup for each row, and the page goes from 40 ms to 2.9 s."))

    pair("WFR-5", "field-name", {
        "pull_request": "Add the pickup window to the parcel response",
        "finding": "low: `pickup_windw` is a typing error, it should be `pickup_window`."},
        ("public", "Field name · parcel locker response", finding(new=True, behaviour=False, forever=True), {
            "diff": "+    \"pickup_windw\": window.isoformat(),",
            "context": "file: api/public/v2/parcel.py\nrelease: v2 goes live for 60 partners with this merge (auto deploy)\nCONTRIBUTING: a field of a public response is never renamed or removed inside a major version"},
         "After the merge partners read the field, and the repository does not permit a rename inside the version."),
        ("local", "Local name · parcel locker helper", finding(new=True, behaviour=False), {
            "diff": "+    pickup_windw = window.isoformat()\n+    return {\"pickup_window\": pickup_windw}",
            "context": "file: api/public/v2/parcel.py\nthe name is used on these two lines only\nCONTRIBUTING: names are English words; the spelling bot opens an issue each Friday"},
         "Only a local variable has the typing error; the response field is right, so just readability suffers."))

    pair("WFR-5", "empty-basket", {
        "pull_request": "Discount codes for the garden centre shop",
        "finding": "A code of 10 EUR on a basket of 6 EUR gives a total of -4 EUR.",
        "diff": "+    total = subtotal - code.amount\n+    return Quote(total=total)"},
        ("spec", "Discount larger than basket · garden centre, with rules", finding(), {
            "documents": "docs/discounts.md, approved 2 Oct:\n  4. The total never goes below 0.00. The rest of a code is lost.\ntests/test_discounts.py: no case for a small basket"},
         "The approved rules say that the total stops at zero, and the new line breaks that."),
        ("open", "Discount larger than basket · garden centre, no rules", finding(known=False), {
            "documents": "docs/discounts.md: 'TODO small baskets'\nthread:\n  sales: the customer keeps the rest as credit, no?\n  finance: credit needs a booking account, we have none\n  sales: then maybe refuse the code. let me think\ntests/test_discounts.py: no case for a small basket"},
         "Credit, refusal and a stop at zero are all still possible, and nobody has decided between sales and finance."))

    pair("WFR-5", "null-guard", {
        "pull_request": "Read the frost warning from the new weather feed",
        "finding": "[must-fix] `feed.station` can be null here. Then `.name` raises and the page breaks."},
        ("guarded", "Null station · frost warning page, second commit", finding(true=False), {
            "head": "commit 2 of 2, 7f20c1e 'handle feeds with no station'",
            "code_at_head": text("""
                const station = feed.station;
                if (!station) return <Notice text="No station near you" />;
                return <Warning title={station.name} level={feed.level} />;"""),
            "finding_was_written_on": "3ab9e04 (commit 1)"},
         "The second commit returns before the name is read, so the finding is about old code."),
        ("open", "Null station · frost warning page, first commit", finding(), {
            "head": "commit 2 of 2, 7f20c1e 'format'",
            "code_at_head": text("""
                const station = feed.station;
                return <Warning title={station!.name} level={feed.level} />;"""),
            "finding_was_written_on": "3ab9e04 (commit 1)",
            "feed_docs": "station: object | null. null when the nearest station is over 40 km away (about 3% of places); then show `region` as the title"},
         "The `!` only silences the type checker; about 3% of places have no station and the new page breaks there."))

    pair("WFR-5", "sync-write", {
        "pull_request": "Write an audit record for each door that opens",
        "finding": "high: the audit write is not awaited. If the process stops, the last records are lost."},
        ("accepted", "Audit write · school doors, decision record", finding(accepted=True), {
            "diff": "+  void audit.append({ door, card, at: Date.now() });\n+  return open(door);",
            "decision_record": "ADR 31, accepted 18 Sep: 'A door must open in 150 ms. Audit writes do not block it. We accept the loss of up to 2 s of records on a crash. The door controller keeps its own list for 30 days.'"},
         "The accepted decision record says that the write must not block and that this loss is acceptable."),
        ("required", "Audit write · medicine cabinet, decision record", finding(), {
            "diff": "+  void audit.append({ door, card, at: Date.now() });\n+  return open(door);",
            "decision_record": "ADR 34, accepted 25 Sep: 'For medicine cabinets the record comes first. The cabinet opens only after the audit store confirms the write. ADR 31 does not apply to them.'\nfile in this change: src/cabinet/open.ts"},
         "The file is for medicine cabinets, where the decision record demands a confirmed write before the door opens."))

    pair("WFR-5", "timezone", {
        "pull_request": "Move the tide table to its own module",
        "page_text": "Tides today. The day is the day at the port.",
        "finding": "`datetime.now()` uses the zone of the server. Around midnight the table shows the wrong day."},
        ("moved", "Local time · tide table, moved function", finding(new=False), {
            "diff": text("""
                --- a/site/views.py
                -def today_table(port):
                -    day = datetime.now().date()
                -    return tides.for_day(port, day)
                +++ b/tides/table.py
                +def today_table(port):
                +    day = datetime.now().date()
                +    return tides.for_day(port, day)"""),
            "history": "git log -S'datetime.now().date()' -- site/views.py\n  2023-04-11 first version of the tide page"},
         "The function moved with no edit, and the line is on the base branch since 2023."),
        ("changed", "Local time · tide table, changed function", finding(), {
            "diff": text("""
                --- a/site/views.py
                -def today_table(port):
                -    day = datetime.now(port.zone).date()
                -    return tides.for_day(port, day)
                +++ b/tides/table.py
                +def today_table(port):
                +    day = datetime.now().date()
                +    return tides.for_day(port, day)"""),
            "history": "git log -S'port.zone' -- site/views.py\n  2024-02-02 use the zone of the port (#212, wrong day in Auckland)"},
         "The old code used the zone of the port, and the move dropped it."))

    pair("WFR-5", "sort-stable", {
        "pull_request": "Rank swimmers by time in the club results",
        "finding": "Two swimmers with the same time get rank 1 and rank 2. Shared ranks are usual.",
        "diff": "+    for rank, s in enumerate(sorted(swimmers, key=lambda s: s.time), start=1):\n+        s.rank = rank"},
        ("undecided", "Equal times · swimming club, results page", finding(known=False), {
            "sources": "ticket: 'rank the swimmers by time'\nold page: no ranks at all\nthread:\n  coach A: equal times share the rank, the next one is skipped\n  coach B: in our league the younger one goes first\n  coach A: that is only for finals. or was it?"},
         "The ticket is silent, the old page had no ranks, and two coaches name different rules without an end."),
        ("rulebook", "Equal times · swimming club, league rules", finding(), {
            "sources": "ticket: 'rank the swimmers by time, see league rules 7.3'\nleague rules 7.3: 'Equal times share the rank. The next rank is skipped (1, 1, 3).'\nold page: no ranks at all"},
         "The ticket points to league rule 7.3, which demands shared ranks, and the new code does not do that."))

    pair("WFR-5", "stored-enum", {
        "pull_request": "Keep the state of each greenhouse vent",
        "finding": "minor: the states are stored as 0, 1, 2 by their order in the enum. A new state in the middle changes the meaning of old rows."},
        ("persisted", "Vent state · greenhouse, event history", finding(behaviour=False, forever=True), {
            "diff": "+enum Vent { CLOSED, OPEN, STUCK }\n+  history.append(new Row(ventId, state.ordinal(), clock.instant()));",
            "storage": "history is append-only and kept 10 years; nobody can rewrite a row\nthe insurer reads the table directly and needs the name of the state in each row\nfirst write: at the merge, 4 rows a second"},
         "From the merge on, rows that nobody may rewrite hold order numbers, so the format cannot be corrected later."),
        ("memory", "Vent state · greenhouse, live view", finding(true=False), {
            "diff": "+enum Vent { CLOSED, OPEN, STUCK }\n+  live.put(ventId, state.ordinal());   // ConcurrentHashMap, read by the same process",
            "storage": "there is no table and no file; the map starts empty in each process and is filled from the sensors, and nothing is sent out"},
         "Nothing is stored: the map lives in one process and is built again at each start, so there are no old rows that could change their meaning."))

    pair("WFR-5", "retry-limit", {
        "pull_request": "Make the vineyard import faster",
        "finding": "P1: when the API answers 429, `fetch_page` gives up after the first try and the import stops. The API guide says: wait for Retry-After, then ask again."},
        ("same", "Rate limit · vineyard import, same request rate", finding(new=False), {
            "diff": "-PAGE = 100\n+PAGE = 500",
            "measurements": "limit of the API: 60 requests a minute, any size\nbase: 48 requests for an import, 429 in 2 of 90 runs\nbranch: 10 requests for an import, 429 in 0 of 30 runs\nfetch_page is not changed"},
         "The missing retry is old code, and the change makes the limit less likely because it sends fewer requests."),
        ("worse", "Rate limit · vineyard import, parallel pages", finding(), {
            "diff": "-for n in pages: rows += fetch_page(n)\n+with ThreadPoolExecutor(40) as pool:\n+    rows = chain.from_iterable(pool.map(fetch_page, pages))",
            "measurements": "limit of the API: 60 requests a minute, any size\nbase: 429 in 2 of 90 runs\nbranch: 429 in 21 of 30 runs, each time the import stopped\nfetch_page is not changed"},
         "The missing retry is old, but 40 parallel requests make it stop 21 of 30 imports."))

    pair("WFR-5", "comment-wrong", {
        "pull_request": "Faster parser for tram stop files",
        "finding": "medium: `lines[1:]` drops the first stop. The first line of the file is data, not a header."},
        ("header", "First line · tram stop parser, file from June", finding(true=False), {
            "diff": "+    for line in lines[1:]:\n+        yield Stop(*line.split(\";\"))",
            "file": "$ head -3 stops.csv\nstop_id;name;lat;lon\n1001;Harbour gate;54.32;10.13\n1002;Old mill;54.33;10.12\n$ python -m parser stops.csv | wc -l ; tail -n +2 stops.csv | wc -l\n412\n412"},
         "The first line holds the column names, and the parser returns all 412 stops."),
        ("data", "First line · tram stop parser, file from July", finding(), {
            "diff": "-    for line in lines:\n+    for line in lines[1:]:\n         yield Stop(*line.split(\";\"))",
            "file": "$ head -3 stops.csv\n1001;Harbour gate;54.32;10.13\n1002;Old mill;54.33;10.12\n1003;Zoo;54.34;10.11\n$ python -m parser stops.csv | wc -l ; cat stops.csv | wc -l\n411\n412"},
         "The file has no header, so the new slice loses stop 1001 (411 of 412)."))

    pair("WFR-5", "duplicate-code", {
        "pull_request": "Export for the beekeeper register",
        "finding": "The date format function exists already in `lib/dates.ts`. Use it here too, so that both give the same day."},
        ("same-result", "Second copy · beekeeper export, equal output", finding(behaviour=False), {
            "diff": "+const day = (d: Date) => d.toISOString().slice(0, 10);",
            "existing": "// lib/dates.ts\nexport const isoDay = (d: Date) => d.toISOString().slice(0, 10);",
            "register_rule": "dates as YYYY-MM-DD in UTC"},
         "Both functions give the same UTC day, so the copy costs only maintenance."),
        ("other-result", "Second copy · beekeeper export, local days", finding(), {
            "diff": "+const day = (d: Date) => d.toLocaleDateString(\"sv-SE\");   // YYYY-MM-DD",
            "existing": "// lib/dates.ts\nexport const isoDay = (d: Date) => d.toISOString().slice(0, 10);",
            "register_rule": "dates as YYYY-MM-DD in UTC\nserver zone: Europe/Stockholm\noutput of this branch for 2026-07-01T22:30:00Z: 2026-07-02"},
         "The copy uses the zone of the server, so late evening entries get the wrong day against the UTC rule."))

    pair("WFR-5", "error-text", {
        "pull_request": "Refuse bookings in the past for the tennis courts",
        "finding": "The API answers 500 for a past date. I expect a 4xx."},
        ("accepted", "Answer for a past date · tennis courts, gateway rule", finding(accepted=True), {
            "diff": "+  if (slot.start < now) throw new PastSlotError(slot);",
            "thread": "author: errors.ts maps each DomainError to 500 on purpose, the old terminals only understand 200 and 500\nowner of the API: right, agreed in March and written in docs/errors.md 'Terminals': 'domain errors answer 500 until the last terminal is gone (2028)'\nreviewer: ok, did not know that"},
         "The owner confirms a written decision that domain errors answer 500 until the old terminals are gone."),
        ("undecided", "Answer for a past date · tennis courts, open thread", finding(known=False), {
            "diff": "+  if (slot.start < now) throw new PastSlotError(slot);",
            "thread": "author: errors.ts has no line for it, so it is 500. which code do you want?\nreviewer: 409? or 422, the web app shows a text only for 422\napp team: we would need 200 with a flag, the terminals crash on 4xx\ndocs/errors.md: no line for past slots"},
         "Three answers are proposed, the clients need different ones, and neither the docs nor an owner has chosen."))

    pair("WFR-5", "rounding", {
        "pull_request": "Show the average rating of each allotment",
        "finding": "An average of 3.45 is 3.4 on the map page and 3.5 here. The map page must round like this page.",
        "diff": "+  <Stars value={Math.round(avg * 10) / 10} />"},
        ("both-open", "Rounding of ratings · allotments, two pages", finding(known=False), {
            "sources": "map page: Math.floor(avg * 10) / 10, since 2022, no comment\nstyle guide: no word on ratings\nthread:\n  design: they must be equal, but which one? rounding down looks harsh\n  gardeners' board: we get complaints both ways, let us talk on Thursday"},
         "Both pages must be equal, but no source says if the number is rounded or cut, and the board has not met yet."),
        ("map-only", "Rounding of ratings · allotments, style guide", finding(new=False), {
            "sources": "map page: Math.floor(avg * 10) / 10, since 2022, no comment\nstyle guide 5.2: 'Ratings are rounded to one decimal, half up.'\nthread:\n  design: so the map page is the wrong one\n  author: right, I do not touch the map here"},
         "The new line follows the style guide; the wrong page is the old map page, which this change does not touch."))

    pair("WFR-5", "expired-card", {
        "pull_request": "Renew library cards online",
        "finding": "A reader with an expired card can renew it here without a visit to the desk."},
        ("no-rule", "Expired card · library renewal, open ticket", finding(known=False), {
            "diff": "+  if (card.reader.id !== session.readerId) return forbidden();\n+  card.validUntil = addYears(today, 1);",
            "sources": "ticket: 'readers renew their card online'\ndesk manual: 'renewal at the desk: check the address on an ID'\nthread:\n  desk: we need the address check for expired cards, I think\n  web team: the ticket has no word on expired cards. who decides that?\n  (no answer)"},
         "The ticket says nothing on expired cards, the desk is not sure, and the question of who decides has no answer."),
        ("ruled", "Expired card · library renewal, answered ticket", finding(accepted=True), {
            "diff": "+  if (card.reader.id !== session.readerId) return forbidden();\n+  card.validUntil = addYears(today, 1);",
            "sources": "ticket: 'readers renew their card online'\ndesk manual: 'renewal at the desk: check the address on an ID'\nticket, comment of the head of the library, 4 Nov: 'Also for cards that expired less than two years ago. No ID check online, we accept that. Older cards are deleted anyway.'"},
         "The head of the library accepted online renewal of expired cards without an ID check in the ticket."))


def depth():
    task("WFR-6", category="engineering", name="How deep must this review be?", ask="How deep must the review of this change be?",
         options={"skip": "No review of the lines; the product and its checks are the same, or a check proves the output.",
                  "light": "A quick look; code moves or changes its form, and the behaviour stays the same.",
                  "standard": "A normal review of the logic and its tests.",
                  "deep": "A careful review by more than one person, because behaviour changes in a sensitive area."},
         shape="classify", input_type="pull request", expertise="practitioner", rule=depth_rule)

    pair("WFR-6", "one-line", {
        "title": "chore: tiny cleanup", "size": "1 file, +1 -1"},
        ("scope", "One line · ferry ticket admin, route guard", change(True, sensitive=True), {
            "diff": text("""
                 // routes/refunds.ts
                -router.post("/refunds", requireRole("finance"), createRefund);
                +router.post("/refunds", requireRole("staff"), createRefund);""")},
         "The line lets every staff member create refunds, which changes authorization and money."),
        ("rows", "One line · ferry ticket admin, refund table", change(True), {
            "diff": text("""
                 // pages/refunds.tsx
                -const PAGE_SIZE = 20;
                +const PAGE_SIZE = 50;   // table of past refunds, read only""")},
         "The page shows more rows at one time; that is a change of behaviour, but not in a sensitive area."))

    pair("WFR-6", "generated-client", {
        "title": "Update the generated client", "size": "214 files, +18,402 -17,977"},
        ("proved", "Generated client · bus fleet API, new generator", change(False, inert=True), {
            "facts": text("""
                all 214 files are under clients/ts/gen/
                api/openapi.yaml: not in this diff
                clients/ts/package.json: not in this diff
                CI job 'gen-check' (new, required since yesterday): runs the pinned generator on main's openapi.yaml, then git diff --exit-code  -> pass
                reason: generator 4.2 came to main last week; it writes the same types with sorted imports and a new file header""")},
         "The required check makes the same files from the unchanged specification, so a person has nothing to add."),
        ("spec-too", "Generated client · bus fleet API, new specification", change(True, sensitive=True), {
            "facts": text("""
                213 files are under clients/ts/gen/
                api/openapi.yaml:
                  -      required: [vehicle_id, driver_id]
                  +      required: [vehicle_id]
                  -        driver_id: { type: string }
                  +        driver: { type: object, properties: { id: { type: string } } }
                CI job 'gen-check' (new, required since yesterday): pass
                users of the API: 3 other companies""")},
         "The specification changes a field of a public API for three other companies; the green check only proves the generation."))

    pair("WFR-6", "rename", {
        "title": "Rename Member to Participant", "size": "63 files, +412 -412"},
        ("pure", "Rename · choir registration, classes only", change(False), {
            "facts": text("""
                done with the rename of the IDE, one commit
                -class Member(Base):
                +class Participant(Base):
                     __tablename__ = "members"
                API schema snapshot test: no change
                queue payload snapshot test: no change
                all 63 files: identifiers and imports only""")},
         "Only identifiers change; the table name, the API and the messages stay the same."),
        ("wire", "Rename · choir registration, with messages", change(True, sensitive=True), {
            "facts": text("""
                done with the rename of the IDE, one commit
                -class Member(Base):
                +class Participant(Base):
                     __tablename__ = "members"
                -    payload = {"type": "Member", "id": self.id}
                +    payload = {"type": "Participant", "id": self.id}
                queue payload snapshot test: updated in this pull request
                readers of the queue: badge printer, newsletter (other repositories)""")},
         "The message type on the queue changes for two readers in other repositories, which is a wire format."))

    pair("WFR-6", "docs-only", {
        "title": "docs: explain the restore steps", "size": "2 files, +61 -8"},
        ("markdown", "Restore guide · archive of village photos", change(False, inert=True), {
            "diff": text("""
                 docs/restore.md
                +1. Stop the writer: `systemctl stop photo-writer`
                +2. Restore the newest dump into a new database
                 README.md
                +See docs/restore.md.
                site build: docs/ is not part of the image (.dockerignore: docs, *.md)""")},
         "Only text files change, and they are not part of the image, so nothing at build or run time is different."),
        ("script", "Restore guide · archive of village photos, with script", change(True, sensitive=True), {
            "diff": text("""
                 docs/restore.md
                +Run `scripts/restore.sh <dump>`.
                 scripts/restore.sh
                +set -e
                +dropdb --if-exists photos
                +createdb photos
                +pg_restore -d photos "$1"
                the on-call guide links to this script""")},
         "Under a docs title the change adds a script that drops the live database before it restores."))

    pair("WFR-6", "lockfile", {
        "title": "Update dependencies", "size": "1 file, +9 -9"},
        ("types", "Lock file · puzzle shop, type packages", change(False, inert=True), {
            "facts": text("""
                -    "@types/node": "24.1.0"
                +    "@types/node": "24.1.3"
                -    "typescript": "5.9.2"
                +    "typescript": "5.9.3"
                both are devDependencies
                bundle: the emitted JavaScript is equal byte for byte before and after (artifact diff in CI)
                CI compiles with the new versions: pass""")},
         "CI proves that the emitted JavaScript is equal byte for byte, so the product does not change."),
        ("session", "Lock file · puzzle shop, login package", change(True, sensitive=True), {
            "facts": text("""
                -    "session-seal": "3.4.1"
                +    "session-seal": "4.0.0"
                changelog 4.0.0: 'cookies are now signed and not encrypted by default; set encrypt: true to keep the old mode'
                src/login.ts: seal(session, { secret })     (no encrypt option)
                CI: pass""")},
         "The new major version stops the encryption of the session cookie because the code does not set the option."))

    pair("WFR-6", "flag", {
        "title": "Turn on the new route planner", "size": "1 file, +1 -1"},
        ("planner", "Feature switch · bicycle courier app", change(True), {
            "facts": text("""
                -new_planner: 0%
                +new_planner: 10%
                the new planner only sorts the stops of a day in another order
                a courier can switch back in the app
                no price, address or permission depends on it""")},
         "Ten percent of the couriers get another order of stops; the behaviour changes, but nothing sensitive."),
        ("payout", "Feature switch · bicycle courier app, payouts", change(True, sensitive=True), {
            "facts": text("""
                -new_planner: 0%
                +new_planner: 10%
                the planner's distance is also the base of the weekly payout: payout = km * rate
                old and new distance differ by up to 14% on the test routes""")},
         "The distance of the planner decides what couriers are paid, so the switch changes money."))

    pair("WFR-6", "move-file", {
        "title": "Split the big module", "size": "9 files, +1,870 -1,866"},
        ("moved", "Module split · orchestra library, loans", change(False), {
            "facts": text("""
                git diff --color-moved: all lines are 'moved', except 4 new import lines
                loans.py -> loans/{issue,return_,fees,mail}.py, loans/__init__.py exports the same names
                tests: not changed, 212 pass
                no module-level state""")},
         "Each line is moved without an edit and the exported names stay, so the behaviour is the same."),
        ("edited", "Module split · orchestra library, fees", change(True), {
            "size": "9 files, +1,871 -1,867",
            "facts": text("""
                git diff --color-moved: 1,865 lines 'moved', 4 new import lines, and
                 # loans/mail.py
                -    if days_late > 3: send_reminder(loan)
                +    if days_late >= 3: send_reminder(loan)
                tests: 1 line changed, 212 pass
                fees are not touched; the reminder has no amount""")},
         "Between the moved lines, the reminder now goes out one day earlier. That is behaviour, but not money or access."))

    pair("WFR-6", "sql", {
        "title": "Clean old carts"},
        ("delete", "Cart cleanup · fabric shop, nightly job", change(True, sensitive=True), {
            "size": "2 files, +4 -0", "diff": text("""
                 jobs/clean_carts.sql
                +DELETE FROM carts
                +WHERE updated_at < now() - interval '30 days'
                +   OR customer_id IS NULL;
                 cron.yaml
                +  clean-carts: "0 3 * * *" """)},
         "A new nightly job deletes stored carts, and the OR also takes fresh carts of guests."),
        ("view", "Cart cleanup · fabric shop, report view", change(True), {
            "size": "1 file, +1 -1", "diff": text("""
                 views/open_carts.sql
                 CREATE OR REPLACE VIEW open_carts AS
                 SELECT * FROM carts
                -WHERE closed_at IS NULL;
                +WHERE closed_at IS NULL AND updated_at >= now() - interval '30 days';
                used by: one internal chart, 'open carts by week'""")},
         "The view hides old carts from one chart; the numbers change, but no stored row does."))

    pair("WFR-6", "types", {
        "title": "Add types to the scheduler", "size": "11 files, +260 -240"},
        ("annotations", "Type hints · dental practice, appointment planner", change(False), {
            "facts": text("""
                -def free_slots(day, chair):
                +def free_slots(day: date, chair: Chair) -> list[Slot]:
                all changed lines are annotations and their imports; mypy --strict passes
                no runtime use of annotations (no pydantic, no dataclass, no get_type_hints)""")},
         "Only annotations change in product code, and nothing reads them at run time."),
        ("dataclass", "Type hints · dental practice, appointment records", change(True), {
            "facts": text("""
                -class Slot:
                -    def __init__(self, start, chair): self.start, self.chair = start, chair
                +@dataclass(order=True)
                +class Slot:
                +    start: datetime
                +    chair: int
                planner.py: the heap holds (start, slot); before, two equal starts compared the slots, raised a TypeError that was caught, and the second slot was skipped""")},
         "The dataclass makes slots comparable, so slots that were skipped before are now offered."))

    pair("WFR-6", "infra", {
        "title": "Tidy the deployment files", "size": "3 files, +19 -19"},
        ("ingress", "Deployment files · bird ringing database", change(True, sensitive=True), {
            "diff": text("""
                 service.yaml
                -  type: ClusterIP
                +  type: LoadBalancer
                 deployment.yaml
                   (keys sorted by name)
                 # the pod serves the admin page on the same port, without login: 'internal only'""")},
         "The service gets a public address, and its admin page has no login."),
        ("sorted", "Deployment files · bird ringing database, key order", change(False, inert=True), {
            "diff": text("""
                 service.yaml, deployment.yaml, ingress.yaml
                   (keys sorted by name)
                 kustomize build overlays/prod | sha256sum
                   main    5c1f...e2
                   branch  5c1f...e2""")},
         "The rendered production files have the same hash on main and on the branch, so nothing that is deployed changes."))

    pair("WFR-6", "test-only", {
        "title": "Fix the slow tests", "size": "4 files, +88 -130"},
        ("helpers", "Test speed · school canteen orders, fixtures", change(False), {
            "facts": text("""
                files: tests/conftest.py, tests/factories.py, tests/test_menu.py, tests/test_orders.py
                a database per session and not per test, each test runs in a transaction
                number of tests: 340 -> 340, coverage 91.2% -> 91.2%, the 25 mutation checks: 25 found -> 25 found
                package build: tests/ is excluded""")},
         "Test code that CI runs is changed, but the same tests check the same things and the product is not touched."),
        ("product", "Test speed · school canteen orders, clock", change(True), {
            "facts": text("""
                files: tests/test_menu.py, tests/test_orders.py, tests/conftest.py, canteen/menu.py
                 # canteen/menu.py
                -    time.sleep(2)            # wait for the kitchen screen to refresh
                +    screen.refreshed.wait(timeout=0.2)
                on timeout the order is shown without the new menu text""")},
         "One product file changes how long the canteen waits for its screen, so orders can show without the new text."))

    pair("WFR-6", "comment-lines", {
        "title": "Comments only", "size": "5 files, +40 -12"},
        ("plain", "Comment lines · planetarium show control", change(False, inert=True), {
            "facts": text("""
                +// The dome motor needs 800 ms to stop. Do not start a new move earlier.
                 all changed lines start with // or are inside /* */
                 build: minified output has the same hash as main
                 test files in this change: none
                 linter directives: none""")},
         "All changed lines are comments, and the build has the same hash as on main."),
        ("directive", "Comment lines · planetarium show control, build tags", change(True), {
            "facts": text("""
                +//go:build !dome_v1
                 package motor
                 all changed lines start with //
                 build for the old dome: motor/soft_stop.go is no longer compiled, the fallback in motor/basic.go is used
                 the fallback stops without the slow phase""")},
         "The comment is a build directive, so the old dome gets the fallback that stops in another way."))
