"""incidents: decisions about failed jobs and about the checks that run before a job.

WFI-1 names the owner of a fix and WFI-2 decides on a retry; the error text is often misleading in both.
WFI-3 compares the verdict of a check with what the job did, and WFI-4 decides if a check result must stop a job.
"""
from . import row, task


def owner_rule(facts):
    """`defect_in` is the place of the wrong code or setting; None when the record leaves two or more places open."""
    if facts["defect_in"] == "application" and facts["same_input_fails_without_this_version"]:
        return "cannot_tell"
    return facts["defect_in"] or "cannot_tell"


def retry_rule(facts):
    """Each fact is True, False, or None when the record shows that the fact is missing."""
    needed = (facts["can_succeed_unchanged"], facts["safe_to_repeat"])
    if False in needed:
        return "do_not_retry"
    if None in needed:
        return "cannot_tell"
    return "retry"


def verdict_rule(facts):
    if facts["verdict"] == "stop" and facts["target_fit"]:
        return "false_block"
    if facts["verdict"] == "go" and not facts["target_fit"]:
        return "false_pass"
    return "correct" if facts["reason_true"] else "wrong_reason"


def gate_rule(facts):
    if not facts["job_uses_it"]:
        return "pass"
    if facts["job_can_finish_right_without_it"]:
        return "warn"
    return "block"


def define():
    define_owner()
    define_retry()
    define_verdict()
    define_gate()


def define_owner():
    task("WFI-1", category="support", name="Who must fix this failure?", ask="Who must fix this failure?",
         options={"application": "The fix goes into the code of this application.",
                  "shared_library": "The fix goes into a library that several applications import.",
                  "platform": "The fix goes into the layer that runs the applications.",
                  "customer_setup": "The customer must change a file, an account, a grant or a setting.",
                  "cannot_tell": "The evidence leaves two or more owners possible."},
         shape="route", input_type="failure report", expertise="practitioner", rule=owner_rule, abstain="cannot_tell")

    letters = {
        "ticket": "Fernmoor Clinic: no recall letters since Tuesday. The job page says that the inkwell library cannot load a font. "
                  "Please send this to the inkwell maintainers.",
        "job_log": """08:00:04 letterpress 7.2.0 start batch=fernmoor-0914 letters=212
08:00:09 template=recall-v3 font="Merida Clinic"
08:00:09 WARN  inkwell.render: glyph table is empty
08:00:09 ERROR inkwell.FontLoadError: cannot load "Merida Clinic" from /work/fonts/merida-clinic.ttf
08:00:09 batch failed, 0 of 212 letters written"""}
    row("WFI-1", "letters-font-stream", pair="letters", title="Recall letters not printed · Fernmoor Clinic, ticket 5520",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "shared library"},
        state=letters | {
            "font_files": """asset store  fernmoor/merida-clinic.ttf  188,420 bytes  uploaded 14 months ago
job disk     /work/fonts/merida-clinic.ttf        0 bytes  written 08:00:08""",
            "letterpress_7.1.4_to_7.2.0": """ def fetch_font(name, dst):
     src = assets.open(name)
+    log.debug("font sha %s", sha256(src.read()))
     dst.write(src.read())""",
            "support_note": "Batch fernmoor-0907 ran on 7.1.4 with the same template and printed 198 letters."},
        why="Release 7.2.0 reads the font stream for a log line before it writes the file, so the job disk gets 0 bytes; the stored font is whole.")
    row("WFI-1", "letters-font-upload", pair="letters", title="Recall letters not printed · Fernmoor Clinic, ticket 5563",
        facts={"defect_in": "customer_setup", "same_input_fails_without_this_version": True, "error_names": "shared library"},
        state=letters | {
            "font_files": """asset store  fernmoor/merida-clinic.ttf  0 bytes  uploaded Mon 16:52 by clinic admin (web form)
form log     file chosen in the browser: merida-clinic.ttf, 0 bytes; received: 0 bytes
job disk     /work/fonts/merida-clinic.ttf  0 bytes  written 08:00:08""",
            "letterpress_7.1.4_to_7.2.0": """ def fetch_font(name, dst):
     src = assets.open(name)
+    log.debug("font name %s", name)
     dst.write(src.read())""",
            "support_note": "I ran batch fernmoor-0914 again on 7.1.4. Same FontLoadError. 31 other clinics printed on 7.2.0 today."},
        why="The font that the clinic admin uploaded on Monday has 0 bytes, and the old version fails with it too.")

    prices = {
        "alert": "price-import failed for supplier list 'Oster & Lind spring'. Text shown to the shop: \"Your file has invalid numbers. "
                 "Correct the file and upload it again.\"",
        "trace": """price_import/load.py:88   load_supplier_list
tablekit/reader.py:301    read
tablekit/reader.py:417    _to_number
ValueError: '1.204,50' is not a number (row 2, column unit_price)""",
        "help_page": "Price import accepts lists with a decimal point or a decimal comma. Choose the number style on the upload form. "
                     "(The shop chose: decimal comma.)"}
    row("WFI-1", "prices-reader-release", pair="prices", title="Supplier price list rejected · homeware shop, spring list",
        facts={"defect_in": "shared_library", "same_input_fails_without_this_version": True, "error_names": "customer file"},
        state=prices | {
            "call_in_price_import": 'rows = tablekit.read(path, decimal=form.decimal, group=form.group)   # "," and "."',
            "same_file_elsewhere": """application      tablekit   call                                 result
price-import     4.2.0      decimal=",", group="."               ValueError
shelf-planner    4.2.0      decimal=",", group="."               ValueError
returns-desk     4.1.3      decimal=",", group="."               1,316 rows"""},
        why="Two applications pass the right arguments and both fail on tablekit 4.2.0, while 4.1.3 reads the same file.")
    row("WFI-1", "prices-reader-call", pair="prices", title="Supplier price list rejected · homeware shop, second report",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "customer file"},
        state=prices | {
            "call_in_price_import": "rows = tablekit.read(path)",
            "same_file_elsewhere": """application      tablekit   call                                 result
shelf-planner    4.2.0      decimal=",", group="."               1,316 rows
returns-desk     4.1.3      decimal=",", group="."               1,316 rows
tablekit manual, read(): decimal defaults to "." in every version; pass it for other styles."""},
        why="The library reads the file when it gets the number style, but price-import calls it without the style that the shop chose.")

    transcode = {
        "page": "[P2] reelcut: 'worker lost' on job 88131 (documentary master, 94 min). Exit code 137. Runbook hint for 137: the job used "
                "too much memory, ask the application team.",
        "job_log": """13:02:11 reelcut 6.0.1 start input=master_94min.mov limit=8GiB
13:02:40 stage=decode 4%
13:19:55 stage=decode 57%
13:20:07 <log ends>"""}
    row("WFI-1", "transcode-drain", pair="transcode", title="Video job lost its worker · documentary master, job 88131",
        facts={"defect_in": "platform", "same_input_fails_without_this_version": True, "error_names": "application"},
        state=transcode | {
            "memory_GiB": "13:05 1.0 | 13:10 1.1 | 13:15 1.1 | 13:20 1.1",
            "cluster_events": """13:20:06 node pool 'media' image update: node m-14 drain started, grace period 0s
13:20:07 node m-14: 9 pods stopped (reelcut 2, captioner 3, thumbs 3, audio-tag 1)
13:21:30 node m-14 back in service""",
            "platform_handbook": "Node updates give a running job 30 minutes to end before its pod is stopped."},
        why="Memory stayed at 1.1 of 8 GiB, and a node update stopped nine pods with no grace period although the handbook promises 30 minutes.")
    row("WFI-1", "transcode-frames", pair="transcode", title="Video job lost its worker · documentary master, second attempt",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "application"},
        state=transcode | {
            "memory_GiB": "13:05 2.0 | 13:10 4.1 | 13:15 6.0 | 13:20 8.0",
            "cluster_events": """12:20:06 node pool 'media' image update: node m-11 drain started, grace period 30m
12:41:12 node m-11: last pod ended
13:20:07 node m-14: container reelcut-88131 stopped, memory limit""",
            "comparison": "reelcut 5.8 on the same master: peak 1.2 GiB, done in 31 min. Change in 6.0: `for f in reader: encode(f)` became "
                          "`frames = list(reader)` and then `encode_all(frames)`."},
        why="Memory grows to the limit because 6.0 keeps all frames in a list; version 5.8 did the same master in 1.2 GiB.")

    roster = {
        "customer_message": "Hello, the timetable has shown no new pupils since Monday. Our roster system is fine, we use it all day. "
                            "Your update on Sunday broke the sync. - office, Alderbrook School",
        "sync_log": """Mon 05:30 roster-sync 3.8.0  GET /v2/pupils?changed_since=...  403 {"error":"forbidden"}
Tue 05:30 roster-sync 3.8.0  GET /v2/pupils?changed_since=...  403 {"error":"forbidden"}
Sun 05:30 roster-sync 3.7.2  GET /v2/pupils?changed_since=...  200 (4 pupils)""",
        "changes_last_week": "Sunday 21:00: roster-sync 3.8.0 (new user agent, new page size). Sunday 23:00: platform moved outbound traffic "
                             "of this region to new addresses."}
    row("WFI-1", "roster-scope", pair="roster", title="Roster sync refused · Alderbrook School, Wednesday",
        facts={"defect_in": "customer_setup", "same_input_fails_without_this_version": True, "error_names": "application"},
        state=roster | {
            "roster_system_key_page": """key 'timetable'  created 2 years ago  last change Sun 18:14 by school-admin
  scopes before:  staff.read, pupils.read, rooms.read
  scopes now:     staff.read, rooms.read
allowed addresses: any""",
            "test": "Same key from a laptop with a plain HTTP client: /v2/rooms 200, /v2/pupils 403."},
        why="The school's admin removed pupils.read from the key on Sunday, and a plain client gets the same 403 for pupils only.")
    row("WFI-1", "roster-open", pair="roster", title="Roster sync refused · Alderbrook School, first look",
        facts={"defect_in": None, "same_input_fails_without_this_version": None, "error_names": "application"},
        state=roster | {
            "roster_system_key_page": "Asked the school for a screenshot of the key page (scopes, allowed addresses, last change). No answer yet.",
            "test": "No request made from another client. The key is held in the school's own vault, so we cannot use it from a laptop. "
                    "3.7.2 has not been started again since Sunday. No other school uses this roster system."},
        why="A changed key, the new addresses and the 3.8.0 request can each give this 403, and the key page and every comparison are missing.")

    certs = {
        "error": "nethelm.TlsError: certificate verify failed: certificate has expired (host tides.harbourdata.example)",
        "who_sees_it": """application     nethelm   tides.harbourdata.example
berth-planner   2.9.0     TlsError since 1 May 00:00
pilot-roster    2.9.0     TlsError since 1 May 00:00""",
        "note_from_on_call": "The text says that their certificate has expired. I am going to write to Harbour Data and ask them to renew it."}
    row("WFI-1", "certs-bundle", pair="certs", title="Tide data not loaded · berth planner, 1 May",
        facts={"defect_in": "shared_library", "same_input_fails_without_this_version": True, "error_names": "customer source"},
        state=certs | {
            "from_a_shell_in_the_berth_planner_pod": """$ httpget https://tides.harbourdata.example/health     (uses the system root list)
200 OK
server certificate: valid 3 Feb - 3 Feb next year, issuer Northgate Root 2
chain sent by the server: certificate, Northgate Root 2 signed by Northgate Root 1 (for old clients)""",
            "root_lists": """system list            Northgate Root 2   (valid 11 more years)
nethelm 2.9.0 wheel    nethelm/roots.pem: Northgate Root 1 (ended 30 Apr), no Northgate Root 2
tug-billing uses nethelm 2.8.4 (reads the system list): 200 OK"""},
        why="The server certificate is valid. The root list inside nethelm 2.9.0 knows only the old root, which ended on 30 April.")
    row("WFI-1", "certs-proxy", pair="certs", title="Tide data not loaded · berth planner, 1 May, second shift",
        facts={"defect_in": "platform", "same_input_fails_without_this_version": True, "error_names": "customer source"},
        state=certs | {
            "from_a_shell_in_the_berth_planner_pod": """$ httpget https://tides.harbourdata.example/health     (uses the system root list)
certificate has expired
presented certificate: subject tides.harbourdata.example, ended 30 Apr, issuer Cluster Proxy CA (outbound proxy of the cluster)""",
            "other_tests": """from an office laptop: 200 OK, server certificate valid 3 Feb - 3 Feb next year
tug-billing, nethelm 2.8.4, same cluster: TlsError since 1 May 00:00"""},
        why="Inside the cluster the expired certificate belongs to the outbound proxy, and all clients there fail; the real server is fine.")

    stock = {
        "screen_text": "SourceFileError: your stock sheet cannot be read. Contact the person who made the sheet.",
        "context": "Greenrow Garden Centre uploads one sheet each evening. The upload guide says: keep the header names from the template; "
                   "extra columns and hidden columns are allowed."}
    row("WFI-1", "stock-hidden-column", pair="stock", title="Evening stock sheet fails · Greenrow Garden Centre, 6 June",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "customer file"},
        state=stock | {
            "sheet_6_June": """sha 91c2..  opens in the desktop viewer, 740 rows
A sku | B name | C (hidden) buyer note | D on_hand | E bin""",
            "log": """potting-shed 5.4.0
map: sku=A name=B on_hand=C bin=D
row 2: on_hand='ask Joan' -> not an integer -> SourceFileError""",
            "replay": "potting-shed 5.3.6, sha 91c2..: 740 rows loaded"},
        why="Hidden columns are allowed, but 5.4.0 reads on_hand from the hidden column C; 5.3.6 loads the same sheet.")
    row("WFI-1", "stock-locked-sheet", pair="stock", title="Evening stock sheet fails · Greenrow Garden Centre, 7 June",
        facts={"defect_in": "customer_setup", "same_input_fails_without_this_version": True, "error_names": "customer file"},
        state=stock | {
            "sheet_7_June": """sha 0d77..  desktop viewer: asks for a password, then closes
size 61 KB, saved 18:02""",
            "log": """potting-shed 5.4.0
open: container is encrypted -> SourceFileError
(5.4.0 also changed how hidden columns are read, see the release note)""",
            "replay": "potting-shed 5.3.6, sha 0d77..: SourceFileError"},
        why="The sheet was saved with a password: the viewer and the old version cannot open it, so the release change is not the cause.")

    sensors = {
        "incident_text": "glasshouse-reader cannot log in to the sensor hub at Vantner Growers. Hub answer: `LOGIN_REJECTED`. Started on the 14th. "
                         "Vantner say that they set a new password on the 13th and saved it in our settings page the same day."}
    row("WFI-1", "sensors-stale-secret", pair="sensors", title="Sensor hub login rejected · Vantner Growers, case 311",
        facts={"defect_in": "platform", "same_input_fails_without_this_version": True, "error_names": "customer account"},
        state={"secret_store": """name: vantner/hub-password
stored versions: v6 (3 March), v7 (13th, 15:40, from settings page)
sync agent, node g-02: last sync 12th 22:10, state=error "queue full"
version mounted in the glasshouse-reader pod: v6
version mounted in two other applications on g-02: older than the store"""} | sensors | {
            "manual_login": "Support call with Vantner: they typed the new password in the hub console. Accepted."},
        why="The customer saved v7 and it works in the hub, but the platform's sync agent stopped and still mounts v6.")
    row("WFI-1", "sensors-hub-policy", pair="sensors", title="Sensor hub login rejected · Vantner Growers, case 326",
        facts={"defect_in": "customer_setup", "same_input_fails_without_this_version": True, "error_names": "customer account"},
        state={"secret_store": """name: vantner/hub-password
stored versions: v6 (3 March), v7 (13th, 15:40, from settings page)
sync agent, node g-02: last sync 14th 06:10, state=ok (one retry on the 12th, "queue full")
version mounted in the glasshouse-reader pod: v7"""} | sensors | {
            "manual_login": "Support call with Vantner: they typed the new password in the hub console. Rejected. Hub user list: reader-01, "
                            "status 'must confirm new password at first login'."},
        why="The pod has the current password, and the hub rejects it by hand too because the user must first confirm it there.")

    ledger = {
        "defect_report": "Bank file export 'quarter close' was refused by the receiving bank: line 118 has 11 fields, the format needs 12. "
                         "The last field (memo) is empty on that line. The exporter shows `ledgerfmt.join_fields` at the bottom of the trace.",
        "source_row_118": ["2031-06-30", "GB-OPS", "4410", "C", "1290.00", "EUR", "INV-0071", "", "N", "0", "batch7", ""],
        "ledgerfmt_manual": "join_fields(values, sep) writes every value, also empty ones. Output always has len(values) fields."}
    row("WFI-1", "ledger-join", pair="ledger", title="Bank export refused · quarter close file, line 118",
        facts={"defect_in": "shared_library", "same_input_fails_without_this_version": True, "error_names": "shared library"},
        state=ledger | {
            "exporter_code": """values = [to_text(v) for v in row]
line = ledgerfmt.join_fields(values, ";")""",
            "small_test_without_exporter": """>>> import ledgerfmt; ledgerfmt.__version__
'1.12.0'
>>> ledgerfmt.join_fields(["a", "b", ""], ";")
'a;b'"""},
        why="A three-value test without the exporter also loses the empty last field, against the library's own manual.")
    row("WFI-1", "ledger-trim", pair="ledger", title="Bank export refused · quarter close file, repeat report",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "shared library"},
        state=ledger | {
            "exporter_code": """values = [to_text(v) for v in row]
while values and not values[-1]:
    values.pop()
line = ledgerfmt.join_fields(values, ";")""",
            "small_test_without_exporter": """>>> import ledgerfmt; ledgerfmt.__version__
'1.12.0'
>>> ledgerfmt.join_fields(["a", "b", ""], ";")
'a;b;'"""},
        why="The library keeps the empty last field; the exporter removes empty values from the end before it calls the library.")

    takings = {
        "complaint": "The daily takings report for the ferry kiosks that arrived this morning is for the wrong day. It says 29 March, we need 30 March. "
                     "The kiosk software is the same as last week.",
        "job_setting": "report: kiosk-takings | schedule: 00:30 Europe/Lisbon, daily | content: the local day that ended at the last midnight"}
    row("WFI-1", "takings-scheduler", pair="takings", title="Takings report shows another day · ferry kiosks, 31 March",
        facts={"defect_in": "platform", "same_input_fails_without_this_version": True, "error_names": "application"},
        state=takings | {
            "scheduler_history": """fired 2031-03-30 23:30 Lisbon  kiosk-takings     payload.local_time=2031-03-30T23:30
fired 2031-03-30 23:30 Lisbon  deckhand-roster   (set to 00:30 Lisbon)
fired 2031-03-30 23:30 Lisbon  fuel-log          (set to 00:30 Lisbon)
scheduler 9.1 installed 2031-03-30 12:00; clocks in Lisbon went forward 2031-03-30 01:00""",
            "report_code": "day = payload.local_time.date() - one_day"},
        why="The scheduler fired three different jobs an hour before their set time, so the last ended day at that moment was 29 March.")
    row("WFI-1", "takings-utc-day", pair="takings", title="Takings report shows another day · ferry kiosks, 31 March, copy 2",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "application"},
        state=takings | {
            "scheduler_history": """fired 2031-03-31 00:30 Lisbon  kiosk-takings     payload.local_time=2031-03-31T00:30
fired 2031-03-31 00:30 Lisbon  deckhand-roster   (set to 00:30 Lisbon)
fired 2031-03-31 00:30 Lisbon  fuel-log          (set to 00:30 Lisbon)
scheduler 9.1 installed 2031-03-30 12:00; clocks in Lisbon went forward 2031-03-30 01:00 (now UTC+1)""",
            "report_code": "day = clock.now_utc().date() - one_day"},
        why="The scheduler fired at the set local time; the report takes the day from UTC, where it was still 30 March 23:30.")

    hooks = {
        "alert_text": "hooksafe.SignatureInvalid on 1 of 6 order messages from the florist's shop system. Channel: 'looks like the hooksafe "
                      "upgrade, two other teams took it last week too'."}
    row("WFI-1", "hooks-old-key", pair="hooks", title="Order messages rejected · florist shop system, 14:10",
        facts={"defect_in": "customer_setup", "same_input_fails_without_this_version": True, "error_names": "shared library"},
        state=hooks | {
            "messages": """id    sender node   body (start)                              hooksafe
o-41  shop-a        {"to":"Zoë Marsh","item":"tulips"         valid
o-42  shop-b        {"to":"Ian Holt","item":"fern"            INVALID
o-43  shop-a        {"to":"Ada Lyle","item":"roses"           valid""",
            "check_by_hand": """hmac-sha256 over the raw bytes with a command line tool
o-42 with the current key  -> does not match the header
o-42 with the key that the florist replaced on 2 June -> matches the header""",
            "florist_settings": "Node list: shop-a (key of 2 June), shop-b (key of 9 January)"},
        why="A separate tool shows that shop-b still signs with the replaced key; the florist must update that node.")
    row("WFI-1", "hooks-accents", pair="hooks", title="Order messages rejected · florist shop system, 16:35",
        facts={"defect_in": "shared_library", "same_input_fails_without_this_version": True, "error_names": "shared library"},
        state=hooks | {
            "messages": """id    sender node   body (start)                              hooksafe
o-41  shop-a        {"to":"Zoë Marsh","item":"tulips"         INVALID
o-42  shop-b        {"to":"Ian Holt","item":"fern"            valid
o-43  shop-a        {"to":"Ada Lyle","item":"roses"           valid""",
            "check_by_hand": """hmac-sha256 over the raw bytes with a command line tool
o-41 with the current key  -> matches the header
our handler passes request.raw_body and the current key to hooksafe.verify()""",
            "hooksafe_source": """def verify(raw, key, header):
    text = raw.decode("utf-8").encode("ascii", "ignore")
    return compare(hmac_sha256(key, text), header)"""},
        why="The signature is right over the raw bytes; hooksafe drops the non-ASCII letter before it computes the hash.")

    scores = {
        "player_reports": "From 19:00 to 19:22 the leaderboard of Marble Rush showed 'Bad gateway (502)'. It works now. Many players blame the "
                          "12.4 game server update.",
        "deploy_calendar": """18:59  marble-scores 12.4 (application team)
18:59  edge gateway 3.1 (platform team)
19:22  both returned to the previous version in one rollback"""}
    row("WFI-1", "scores-route", pair="scores", title="Leaderboard answered 502 · Marble Rush, evening of the 8th",
        facts={"defect_in": "platform", "same_input_fails_without_this_version": True, "error_names": "gateway"},
        state=scores | {
            "gateway_log": """19:00:02 GET /scores/top 502 upstream=none reason="no route for pool 'marble-scores'"
19:00:02 GET /friends    502 upstream=none reason="no route for pool 'marble-social'"
(41,300 lines, all upstream=none)""",
            "marble_scores_log": "19:00-19:22: health checks 200 from the node, no requests from the gateway",
            "gateway_3.1_change": "pool names: '-' is now converted to '_' when the route table is built"},
        why="Gateway 3.1 lost the routes of two services, and the healthy score service got no requests at all.")
    row("WFI-1", "scores-open", pair="scores", title="Leaderboard answered 502 · Marble Rush, evening of the 9th",
        facts={"defect_in": None, "same_input_fails_without_this_version": None, "error_names": "gateway"},
        state=scores | {
            "gateway_log": "Counter only: 41,300 responses with status 502. Request lines are kept for 2 hours; this was read the next day.",
            "marble_scores_log": "Pods were replaced in the rollback. Their logs were on the pod disk and are gone.",
            "attempt_to_repeat": "Test stand has gateway 2.9 and no licence for 3.1. marble-scores 12.4 alone on the stand: not started yet."},
        why="Both the application and the gateway changed at 18:59 and went back together, and the logs that would separate them are gone.")

    captions = {
        "summary": "caption-maker hangs on some lectures: no output, no CPU, until the 3 h limit. The team moved to caption-maker 4.0 on "
                   "Monday, and that release also brought poolkit 2.0. The last line in the log is from the speech model: 'segment 212 queued'.",
        "other_user_of_poolkit": "slide-index runs poolkit 2.0 as well."}
    row("WFI-1", "captions-dump", pair="captions", title="Lecture captions never end · university media team, Tuesday",
        facts={"defect_in": "shared_library", "same_input_fails_without_this_version": True, "error_names": "speech model"},
        state=captions | {
            "thread_dump": """Thread worker-3  waiting for lock  poolkit/pool.py:140 _resize  (holds: pool.stats_lock)
Thread reaper    waiting for lock  poolkit/reaper.py:58 _sweep  (holds: pool.size_lock)
Thread main      waiting           poolkit/pool.py:201 result
pool.py:138   with self.stats_lock:
pool.py:140       with self.size_lock:
reaper.py:55  with self.size_lock:
reaper.py:58      with self.stats_lock:""",
            "slide_index_last_week": "2 hangs, dump shows the same two poolkit frames"},
        why="Two poolkit threads take the same two internal locks in opposite order, and a second application hangs in the same frames.")
    row("WFI-1", "captions-open", pair="captions", title="Lecture captions never end · university media team, Monday",
        facts={"defect_in": None, "same_input_fails_without_this_version": None, "error_names": "speech model"},
        state=captions | {
            "thread_dump": "None. The 3 h limit stopped the container before somebody could attach. Dump on timeout is off; request to turn it on is open.",
            "slide_index_last_week": "0 hangs. It starts poolkit with size=1, so it has no resize and no reaper thread.",
            "caption_maker_4.0_notes": "New segment queue between the model and the writer. poolkit 1.8 -> 2.0. 4.0 has not been run with poolkit 1.8."},
        why="The new queue in the application and the new poolkit are both possible, there is no thread dump, and slide-index does not use the same path.")

    reorder = {
        "error": "SourceTimeout: the pharmacy database did not finish in 1800 s. Suggested action: ask the customer to add capacity.",
        "background": "Weekend: Lindqvist Pharmacies moved their database to another host. Same weekend: reorder-bot went from 2.9 to 3.0."}
    row("WFI-1", "reorder-statements", pair="reorder", title="Nightly reorder timed out · Lindqvist Pharmacies, note A",
        facts={"defect_in": "application", "same_input_fails_without_this_version": False, "error_names": "customer database"},
        state=reorder | {
            "database_statement_log": """Mon 01:00 to 01:30, client reorder-bot 3.0
count    mean    text
48,211   37 ms   select price, pack from price_list where sku = ?
     1   0.4 s   select sku from open_orders""",
            "run_history_on_the_new_host": """Mon 01:00  reorder-bot 3.0   1800 s  timeout
Mon 09:15  reorder-bot 2.9     71 s  ok (one statement: open_orders join price_list)"""},
        why="On the new host version 2.9 finishes in 71 s with one join, while 3.0 sends 48,211 single statements.")
    row("WFI-1", "reorder-open", pair="reorder", title="Nightly reorder timed out · Lindqvist Pharmacies, note B",
        facts={"defect_in": None, "same_input_fails_without_this_version": None, "error_names": "customer database"},
        state=reorder | {
            "database_statement_log": "Off on the new host. The customer's administrator can turn it on from Thursday.",
            "run_history_on_the_new_host": """Mon 01:00  reorder-bot 3.0   1800 s  timeout, last line "loading prices"
(2.9 has not run on the new host. 3.0 never ran on the old host.)""",
            "release_note_3.0": "Price loading was rewritten."},
        why="The new host and the new price loading started together, and there is no statement log and no run that separates them.")


def define_retry():
    task("WFI-2", category="engineering", name="Is a retry useful?", ask="Should the system send the same call again later?",
         options={"retry": "The same call can succeed later without a person, and a second run does no harm.",
                  "do_not_retry": "A person must change something first, or a second run can do the work twice.",
                  "cannot_tell": "A fact that decides this is missing from the record."},
         shape="classify", input_type="error report", expertise="practitioner", rule=retry_rule, abstain="cannot_tell")

    parcels = {
        "exception": """parceltrack.errors.CredentialRefused: the carrier refused our credentials
  at parceltrack/client.py:77 in refresh_token
  at labels/track.py:31 in poll_status""",
        "client_py_70_78": """resp = http.post(TOKEN_URL, data=form)
if resp.status != 200:
    raise CredentialRefused("the carrier refused our credentials")""",
        "ops_comment": "Credentials again. Somebody has to ask the carrier for a new key."}
    row("WFI-2", "parcels-token-busy", pair="parcels", title="Carrier token request fails · parcel tracking, 09:00 poll",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "bad credentials"},
        state=parcels | {"wire_log": """09:00:01 POST /oauth/token -> 429
  retry-after: 40
  {"message":"61 token requests in the last minute, 60 allowed"}
08:59:58 POST /oauth/token -> 200 (same key)"""},
        why="The reply is a 429 with retry-after 40, and the same key got a token three seconds earlier.")
    row("WFI-2", "parcels-token-closed", pair="parcels", title="Carrier token request fails · parcel tracking, 11:00 poll",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "bad credentials"},
        state=parcels | {"wire_log": """11:00:01 POST /oauth/token -> 401
  {"message":"client 'labels-prod' closed by account owner at 10:42"}
10:41:58 POST /oauth/token -> 200 (same key)"""},
        why="The account owner closed the client at 10:42, so the same key cannot work again until a person makes a new one.")

    tides = {
        "failure": "ConnectionError: name lookup failed for the tide API host. Class NetworkError (transient=True in our error table).",
        "service_doc": "Regions: eu-north, eu-south, ap-east. The API host is https://api.<region>.tidewell.example. "
                       "One key works in all regions. The API gives a height for each 10 minutes, for 14 days ahead."}
    row("WFI-2", "tides-region-name", pair="tides", title="Host name lookup fails · tide height import, new site",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "network fault"},
        state={"settings_file": "site: Skerry Point\nregion: eu-nroth\ninterval: 10m"} | tides | {
            "lookup_tests": """06:10 api.eu-nroth.tidewell.example   NXDOMAIN (node resolver)
06:12 api.eu-nroth.tidewell.example   NXDOMAIN (public resolver)
06:12 www.tidewell.example            203.0.113.20 (node resolver)"""},
        why="The settings file has region eu-nroth, which is not in the region list, so the host will never exist.")
    row("WFI-2", "tides-resolver-restart", pair="tides", title="Host name lookup fails · tide height import, old site",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "network fault"},
        state={"settings_file": "site: Skerry Point\nregion: eu-north\ninterval: 10m"} | tides | {
            "lookup_tests": """06:10 api.eu-north.tidewell.example   SERVFAIL (node resolver)
06:12 api.eu-north.tidewell.example   203.0.113.24 (public resolver)
06:12 www.tidewell.example            SERVFAIL (node resolver)
node resolver: automatic restart 06:09, cache loading, ready in about 3 min; the import only reads"""},
        why="The host name is right and resolves in public; the node resolver answers SERVFAIL for all names during its automatic restart.")

    payouts = {
        "worker_log": """14:30:00 payout run 77, item 12 of 12: seller s-204, 318.40 EUR
14:30:00 POST /payouts
14:30:30 ReadTimeout after 30 s, no response received
14:30:30 bank client: class=Timeout, hint="usually temporary"
14:31:10 GET /health -> 200"""}
    row("WFI-2", "payouts-no-key", pair="payouts", title="Payout request got no answer · craft market, run 77",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": False, "error_looks_like": "temporary timeout"},
        state=payouts | {
            "request": 'POST /payouts\ncontent-type: application/json\n{"to":"s-204","amount":"318.40","currency":"EUR"}',
            "bank_api_guide": "Each accepted POST /payouts creates one payout. The reference is made by the bank and is in the response. Payouts "
                              "are listed on the next working day. A client that sends the request twice pays twice."},
        why="The first POST may have been accepted, it has no key, and the bank's guide says that a second request pays again.")
    row("WFI-2", "payouts-with-key", pair="payouts", title="Payout request got no answer · craft market, run 77 on the new client",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "temporary timeout"},
        state=payouts | {
            "request": 'POST /payouts\ncontent-type: application/json\nrequest-key: run77-s204\n{"to":"s-204","amount":"318.40","currency":"EUR"}',
            "bank_api_guide": "Each accepted POST /payouts creates one payout. The reference is made by the bank and is in the response. Payouts "
                              "are listed on the next working day. A second POST with a request-key seen in the last 7 days returns the first "
                              "result and creates nothing. The worker keeps the key of an item."},
        why="The request carries a key, and the bank returns the first result for a repeated key, so a second POST cannot pay twice.")

    booking = {
        "error": '404 {"code":"PATIENT_NOT_FOUND","detail":"no patient with number 700-418"}',
        "caller": "Reminder service of a dental clinic: GET /search/patients?number=700-418, then it sends one text. The 404 came before any text.",
        "search_service_readme": "Search reads from an index. New and changed records appear in it within 5 minutes. Merged and removed records "
                                 "leave it within 5 minutes."}
    row("WFI-2", "booking-new-patient", pair="booking", title="Patient lookup returns 404 · dental reminders, number 700-418",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "permanent not found"},
        state=booking | {"registry_audit": """10:14:51 700-418 created at the front desk (user: desk-2)
10:14:59 reminder service lookup -> 404
10:15:02 index lag: 95 s"""},
        why="The patient was created eight seconds before the lookup, and the search index follows within five minutes.")
    row("WFI-2", "booking-merged-patient", pair="booking", title="Patient lookup returns 404 · dental reminders, 12 March",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "permanent not found"},
        state=booking | {"registry_audit": """8 March 10:14:51 700-418 created at the front desk (user: desk-2)
9 March 16:20:08 700-418 merged into 612-090, number retired (user: desk-1)
12 March 10:14:59 reminder service lookup -> 404
12 March 10:15:02 index lag: 95 s"""},
        why="The number was merged into another record three days before, so the lookup of 700-418 will stay empty.")

    photos = {
        "response": "HTTP 500 Internal Server Error\n{\"error\":\"resize failed\",\"file\":\"plate_0931.tif\"}",
        "client_policy_draft": "5xx -> it is their server, send again. 4xx -> it is us, stop.",
        "note": "The resize call replaces the small image if there is one."}
    row("WFI-2", "photos-colour-profile", pair="photos", title="Image resize returns 500 · herbarium scans, plate 0931",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "temporary server fault"},
        state=photos | {"resize_server_log": """Mon 08:02 plate_0930 ok | plate_0931 ERROR no decoder for 16-bit CMYK | plate_0932 ok
Tue 08:02 plate_0931 ERROR no decoder for 16-bit CMYK
Wed 08:02 plate_0931 ERROR no decoder for 16-bit CMYK | plate_1107 ok
decoders in this build: gray8, gray16, rgb8, rgb16, cmyk8"""},
        why="The server has no decoder for this file and gave the same error on three days, while other plates pass.")
    row("WFI-2", "photos-pool-busy", pair="photos", title="Image resize returns 500 · herbarium scans, morning batch",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "temporary server fault"},
        state=photos | {"resize_server_log": """Wed 08:02:10 plate_0930 ok
Wed 08:02:11 plate_0931 ERROR no free decoder slot (64 of 64 in use)
Wed 08:02:11 plate_0932 ERROR no free decoder slot (64 of 64 in use)
Wed 08:02:19 plate_0940 ok | slots in use 22
decoders in this build: gray8, gray16, rgb8, rgb16, cmyk8 | plate_0931: rgb8"""},
        why="All decoder slots were in use for a moment; eight seconds later other plates pass, and the call only replaces an image.")

    maps = {
        "error": "GeoServiceError: 403 Forbidden - limit reached",
        "chat": "dev 1: 403 means that we have no permission.\ndev 2: then no loop on that, it will be 403 for ever.",
        "job": "Adds coordinates to the stops of a school bus plan. It writes a stop only after a good answer and starts at the first stop with no coordinates."}
    row("WFI-2", "maps-daily-count", pair="maps", title="Map service answers 403 · school bus plan, stop 2,001",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "missing permission"},
        state=maps | {"account_page": """plan: Basic
lookups          2,000 of 2,000 per day     next reset 00:00 UTC
saved places        18 of 500               no reset
invoice: paid"""},
        why="The daily lookup count is full and resets at 00:00 UTC, and the job continues at the first open stop.")
    row("WFI-2", "maps-total-count", pair="maps", title="Map service answers 403 · school bus plan, saved stops",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "missing permission"},
        state=maps | {"account_page": """plan: Basic
lookups            512 of 2,000 per day     next reset 00:00 UTC
saved places       500 of 500               no reset (delete places or change the plan)
invoice: paid
failed call: POST /places (save a stop)"""},
        why="The failed call saves a place, and that count is full with no reset until a person deletes places or changes the plan.")

    locks = {
        "migration_output": """step 3/3  ALTER TABLE loans ADD COLUMN renewals int
ERROR: lock wait timeout on table loans after 60 s
transaction rolled back, schema version still 41""",
        "plan": "Library loans database. The migration runs as one transaction from the deploy job. The deploy job can start it again every 15 min until 05:00."}
    row("WFI-2", "locks-backup", pair="locks", title="Schema change waits for a table · library loans, 02:40",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "stuck table"},
        state=locks | {"sessions_at_02_40": """id    user     state    since   holds
512   backup   active   02:05   loans (shared), 71% copied
518   deploy   waiting  02:39   -
backup history: Mon 02:05-02:54, Tue 02:05-02:56, Wed 02:05-02:55"""},
        why="A nightly backup holds the table and ends near 02:55 every day; the failed step was rolled back.")
    row("WFI-2", "locks-no-session-list", pair="locks", title="Schema change waits for a table · library loans, 02:40, second site",
        facts={"can_succeed_unchanged": None, "safe_to_repeat": True, "error_looks_like": "stuck table"},
        state=locks | {"sessions_at_02_40": """ERROR: user deploy may not read the session list
site notes: backup runs 'at night', time not written down. In May an editor window left open held loans for 3 days, until an administrator ended it."""},
        why="The holder of the lock is not visible: it can be a backup that ends or an open session that only an administrator can end.")

    uploads = {
        "device_log": """buoy-17 upload of wave samples, 48 MB
22:10:02 start
22:14:37 31 MB sent
22:14:38 connection reset by peer
22:14:38 link back, signal 3 of 5""",
        "question_from_field_team": "The satellite link drops a few times each night. Can the buoy just start the same upload again?"}
    row("WFI-2", "uploads-by-block", pair="uploads", title="Wave sample upload broken off · buoy 17",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "network fault"},
        state=uploads | {"ingest_api_page": """PUT /samples/{buoy}/{hour}
The body replaces the stored samples of that buoy and hour. A partial body is dropped.
Limits: 200 MB. Request sent: PUT /samples/buoy-17/21"""},
        why="The link is back, and the PUT replaces the samples of that hour, so the same upload can run again.")
    row("WFI-2", "uploads-append", pair="uploads", title="Wave sample upload broken off · buoy 17, old ingest",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": None, "error_looks_like": "network fault"},
        state=uploads | {"ingest_api_page": """POST /samples
Partial bodies: (to be written)
The same samples sent two times: (to be written)
Limits: 200 MB. The store has no read access for us; the team that owns it answers on Monday."""},
        why="The page does not say what happens to 31 MB of a partial body or to double samples, and nobody can look in the store yet.")

    tls = {
        "client_error": "handshake failed: peer certificate is not valid at this time",
        "situation": "The visitor counter of a museum calls the ticket service. The ticket service changes its certificate by an automatic job every 30 days. "
                     "The call reads the free places for a time slot."}
    row("WFI-2", "tls-start-time", pair="tls", title="Certificate not accepted · museum visitor counter, 12:01",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": True, "error_looks_like": "expired certificate"},
        state=tls | {"certificate_seen_by_the_client": """subject      tickets.museum.example
not before   12:05:00 today
not after    12:05:00 in 30 days
client clock 12:01:12 (time server offset 0.0 s)"""},
        why="The new certificate becomes valid at 12:05, four minutes after the call, with no action by a person.")
    row("WFI-2", "tls-no-dates", pair="tls", title="Certificate not accepted · museum visitor counter, report 2",
        facts={"can_succeed_unchanged": None, "safe_to_repeat": True, "error_looks_like": "expired certificate"},
        state=tls | {"certificate_seen_by_the_client": """subject      tickets.museum.example
not before   (not logged at this level)
not after    (not logged at this level)
client clock (not logged at this level)
last change job on the ticket side: result not visible to us"""},
        why="Without the dates, the certificate can be a new one that starts soon or an old one that a failed change job left in place.")

    mailing = {
        "job_log": """newsletter-send, list 'theatre friends', 8,000 addresses
10:00:00 start at address 1
10:21:44 3,100 accepted by mail relay
10:21:45 mail relay: 451 try again later
10:21:45 job ended with error
10:30:00 relay queue length 0""",
        "start_code": "for address in load(list_id):        # always from the first address\n    relay.send(address, body, tag=(campaign_id, address))"}
    row("WFI-2", "mailing-relay-repeats", pair="mailing", title="Newsletter job ended early · theatre friends list",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": False, "error_looks_like": "temporary relay fault"},
        state=mailing | {"mail_relay_settings": """drop repeats by tag: off
rate: 150 per minute
greylist: on (accepts again after 5 min)"""},
        why="The job always starts at the first address and the relay does not drop repeats, so 3,100 people would get the mail twice.")
    row("WFI-2", "mailing-relay-unknown", pair="mailing", title="Newsletter job ended early · theatre friends list, other relay",
        facts={"can_succeed_unchanged": True, "safe_to_repeat": None, "error_looks_like": "temporary relay fault"},
        state=mailing | {"mail_relay_settings": """drop repeats by tag: ${RELAY_DROP_REPEATS}   (value set at the relay host, not in this file)
rate: 150 per minute
greylist: on (accepts again after 5 min)
access to the relay host: requested"""},
        why="The relay may or may not drop the 3,100 repeats; the value of that setting is on a host that nobody has read.")

    recipe = {
        "scheduler_view": "job: recipe-sync (bakery chain)   status: FAILED   reason: UpstreamUnavailable   attempts: 1 of 5",
        "changes_today": "The sync writes each recipe under its id, so a second run changes nothing. 07:30 the test kitchen added 14 recipes. 07:50 the nutrition service had a short outage (closed 07:58).",
        "gateway_text": "08:00:03 502 upstream error (text hidden by gateway policy) trace=7f1c"}
    row("WFI-2", "recipe-trace", pair="recipe", title="Recipe sync ends with 502 · bakery chain, trace 7f1c",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "temporary outage"},
        state=recipe | {"trace_store": """trace 7f1c
08:00:03 recipe-sync -> gateway -> nutrition service
nutrition service: 422 recipe 'rye-crisp-2' ingredient 4: unit 'handful' is not a known unit
gateway: replaced 422 with 502"""},
        why="Behind the 502 is a 422 for an unknown unit in a recipe, which stays wrong until a person edits it.")
    row("WFI-2", "recipe-trace-expired", pair="recipe", title="Recipe sync ends with 502 · bakery chain, read on Friday",
        facts={"can_succeed_unchanged": None, "safe_to_repeat": True, "error_looks_like": "temporary outage"},
        state=recipe | {"trace_store": """trace 7f1c: expired (kept for 1 h)
nutrition service: its own log is not shared with us
gateway policy: 4xx and 5xx from upstream both become 502"""},
        why="The gateway turns bad input and outages into the same 502, both were possible that morning, and the trace has expired.")

    simulate = {
        "message": "JobTimeout: 'flood-model' passed its limit of 3600 s. The word timeout is on our list of temporary errors.",
        "job_card": "input: river snapshot of 1 May (fixed file) | limit_s: 3600, from the job file | writes its result only at the end | starts from zero each time"}
    row("WFI-2", "simulate-four-runs", pair="simulate", title="Flood model passes its time limit · river snapshot, four runs",
        facts={"can_succeed_unchanged": False, "safe_to_repeat": True, "error_looks_like": "temporary timeout"},
        state=simulate | {"runs": """run  start   node load  progress at 3600 s
1    Mon 02  12%        61%
2    Mon 14  70%        60%
3    Tue 02  11%        61%
4    Wed 02  9%         61%"""},
        why="Four runs on the same fixed input reach about 61% at the limit, also on quiet nodes, so the limit or the code must change.")
    row("WFI-2", "simulate-one-run", pair="simulate", title="Flood model passes its time limit · river snapshot, first run",
        facts={"can_succeed_unchanged": None, "safe_to_repeat": True, "error_looks_like": "temporary timeout"},
        state=simulate | {"runs": """run  start   node load      progress at 3600 s
1    Mon 02  (no metrics)   (progress output off)
Snapshot of 1 April: 2,950 s on a quiet node. The May snapshot has more river sections; nobody counted them."""},
        why="One run with no progress and no load data can mean a slow node or an input that is too large for the limit.")


def define_verdict():
    task("WFI-3", category="data", name="Was the pre-run check right?", ask="Was the verdict of the pre-run check right?",
         options={"correct": "The verdict was right, and a STOP gave the true reason.",
                  "false_block": "The check said STOP, but the job finished with the right output.",
                  "false_pass": "The check said GO, but the target was not fit for the job.",
                  "wrong_reason": "STOP was right, but the true cause is not the one that the check gave."},
         shape="verify", input_type="check result and job log", expertise="practitioner", rule=verdict_rule)

    poster = {
        "check": "disk-check  STOP  Free space 12 GB is too small. This job needs 40 GB (table: 'A0 poster, 300 pages').",
        "mode": "report only, week 1 of 4. The job starts after any verdict."}
    row("WFI-3", "poster-space-enough", pair="poster", title="Disk check before a print job · poster shop, order 7714",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state=poster | {"job_log": """order 7714, A0 poster, 300 pages
11:02 start, scratch free 12.0 GB
11:20 page 150, scratch free 5.1 GB (pages sent to the printer are deleted)
11:41 page 300, scratch free 4.8 GB
11:42 WARN scratch below 5 GB
11:42 done, 300 pages, printer count 300"""},
        why="The job printed all 300 pages with 12 GB, because it deletes pages that are sent.")
    row("WFI-3", "poster-space-short", pair="poster", title="Disk check before a print job · poster shop, order 7720",
        facts={"verdict": "stop", "target_fit": False, "reason_true": True},
        state=poster | {"job_log": """order 7720, A0 poster, 300 pages
11:02 start, scratch free 12.0 GB
11:20 page 80, scratch free 5.1 GB
11:33 page 131, scratch free 0.0 GB
11:33 write error on scratch: no space left
11:34 ended, 131 of 300 pages, printer count 0"""},
        why="The scratch disk filled at page 131, which is the reason that the check gave.")

    restore = {
        "check_output": """restore-check v3   scope: archive can be read and is whole
  [ok] archive present      parish-registers.tar   81 GB
  [ok] archive whole        checked 0 of 214 parts in 0.0 s
verdict: GO""",
        "comment": "Volunteer: two green lines, so the archive is good."}
    row("WFI-3", "restore-broken-part", pair="restore", title="Archive check before a restore · parish registers, disk A",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state=restore | {"restore_log": """part 001-118 restored
part 119: checksum differs (stored 5be1, read 90c4), read again: 90c4
restore stopped, 118 of 214 parts
copy of part 119 on the second disk: checksum 5be1"""},
        why="Part 119 is damaged, and the check says that it covers a whole archive although it looked at 0 of 214 parts.")
    row("WFI-3", "restore-whole", pair="restore", title="Archive check before a restore · parish registers, disk B",
        facts={"verdict": "go", "target_fit": True, "reason_true": True},
        state=restore | {"restore_log": """part 001-118 restored
part 119: slow read, 3 attempts, checksum 5be1 = stored 5be1
part 120-214 restored
restore finished, 214 of 214 parts, 40,112 images, index says 40,112"""},
        why="All 214 parts were restored and the image count is the count of the index, so the GO was right for this archive.")

    login = {
        "preflight_json": '{"target":"weather-station-db","verdict":"STOP","reason":"password of user met_reader has expired","source":"last_password_change is older than 90 days"}',
        "override": "Duty officer let the job run at 05:10: 'the storm forecast needs it, try it'. The load reads 64 stations."}
    row("WFI-3", "login-too-many", pair="login", title="Login check before a weather load · station database, 5 May",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state={"job_output": """05:10:14 connect met_reader@weather-station-db
05:10:14 server: login refused, code L-31
05:10:14 load ended, 0 readings"""} | login | {"server_codes": """L-28  password expired
L-31  account locked after 10 wrong passwords
server policy: passwords of service users do not expire"""},
        why="The login failed with L-31, a locked account, and passwords of service users do not expire on this server.")
    row("WFI-3", "login-expired", pair="login", title="Login check before a weather load · station database, 9 May",
        facts={"verdict": "stop", "target_fit": False, "reason_true": True},
        state={"job_output": """05:10:14 connect met_reader@weather-station-db
05:10:14 server: login refused, code L-28
05:10:14 load ended, 0 readings"""} | login | {"server_codes": """L-28  password expired
L-31  account locked after 10 wrong passwords
server policy: passwords end after 90 days for all users"""},
        why="The server refused the login with L-28, password expired, which is the reason in the verdict.")

    audio = {
        "gate_message": "STOP - audio export is not part of this licence. Upgrade the plan to export sound files.",
        "why_the_job_ran": "Oral history project. The gate is new, and its result is not enforced for projects that started before June."}
    row("WFI-3", "audio-exported", pair="audio", title="Licence check before an audio export · oral history project, tape set 1",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state=audio | {"export_result": """interviews in project   412
files written           412   (31.6 GB, all open in the player test)
bucket                  oral-history-out
duration check          412 of 412 equal to the source"""},
        why="All 412 interviews were exported and passed the duration check, although the gate said that the licence does not allow it.")
    row("WFI-3", "audio-bucket", pair="audio", title="Licence check before an audio export · oral history project, tape set 2",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state=audio | {"export_result": """interviews in project   412
rendered to temp        412   (licence server: feature audio-export granted)
files written           0
bucket                  oral-history-out: no such bucket (3 attempts)
exit                    1"""},
        why="The licence server granted the export and the files were rendered; the job failed because the bucket does not exist.")

    seats = {
        "check": """09:00 read-check on table seat_sales: GO
  covers: the job user can read the rows of the table
  steps: connect ok, table exists ok""",
        "job": """09:05 seat-report: user=report_ro, table=seat_sales, day=2 Nov
09:05 rows read: 0
09:05 report written (0 lines), status SUCCESS"""}
    row("WFI-3", "seats-row-policy", pair="seats", title="Read check before a sales report · Lantern Theatre, 2 November",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state=seats | {"box_office_screen": """day     shows   sold
1 Nov   2       611
2 Nov   2       574""", "table_settings": "seat_sales: row filter 'venue = user_venue()'. report_ro has no venue."},
        why="574 seats were sold that day, but the row filter hides all rows from the job user, which the check says it covers.")
    row("WFI-3", "seats-closed-day", pair="seats", title="Read check before a sales report · Lantern Theatre, dark Monday",
        facts={"verdict": "go", "target_fit": True, "reason_true": True},
        state=seats | {"box_office_screen": """day     shows   sold
1 Nov   2       611
2 Nov   0       0       (house closed, stage works)""", "table_settings": "seat_sales: row filter 'venue = user_venue()'. report_ro has venue LANTERN; its report for 1 Nov has 611 seats."},
        why="The house was closed and sold nothing, and the same user read 611 seats for the day before, so an empty report is right.")

    crane = {
        "job_log": """load-plan for quay 4
06:31 read crane limits ... table crane_limits, 6 rows
06:31 crane C5: max_load is null
06:31 cannot plan containers above 20 t for C5
06:31 failed, no plan written""",
        "gate_rule": "The gate sends GO to the job when the result is ready or partial. It sends STOP when the result is not ready. Trial phase: the job runs after a STOP too."}
    row("WFI-3", "crane-partial", pair="crane", title="Master data check before a load plan · quay 4, early shift",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state={"check_result": """crane-data-check   covers: every crane has the limits that the planner needs
crane_limits: 6 of 6 cranes present, 1 empty max_load (C5)
result: partial"""} | crane,
        why="Partial becomes GO, and the planner then failed on the empty limit of C5, which the check covers.")
    row("WFI-3", "crane-not-ready", pair="crane", title="Master data check before a load plan · quay 4, late shift",
        facts={"verdict": "stop", "target_fit": False, "reason_true": True},
        state={"check_result": """crane-data-check   covers: every crane has the limits that the planner needs
crane_limits: 6 of 6 cranes present, 1 empty max_load (C5)
result: not ready"""} | crane,
        why="Not ready becomes STOP, and the planner failed on the same empty limit of C5 that the check names.")

    archive = {
        "check_line": "02:00:00 reach-check  STOP  'archive-db.lab.example port 6100 does not answer (2 s). The host is down or a firewall blocks it.'",
        "runner_setting": "job: sample-export, nightly at 02:00\nstop_on_check: false (until the lab signs the new gate rule, planned for March)"}
    row("WFI-3", "archive-other-path", pair="archive", title="Reach check before a sample export · lab archive, night 1",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state=archive | {"export_log": """02:00:02 WARN reach-check said STOP
02:00:02 connection profile 'lab': via relay archive-relay.lab.example:7443
02:00:03 connected, server archive-db, database samples
02:09:48 88,204 samples exported; count(*) on server 88,204
02:09:48 done"""},
        why="The job reaches the database through a relay and exported all 88,204 samples; the direct port is not used.")
    row("WFI-3", "archive-no-database", pair="archive", title="Reach check before a sample export · lab archive, night 2",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state=archive | {"export_log": """02:00:02 WARN reach-check said STOP
02:00:02 connection profile 'lab': direct archive-db.lab.example:6100
02:00:06 connected after 3.1 s, server archive-db
02:00:06 server: database 'samples' does not exist (databases: samples_2030, samples_2031)
02:00:06 failed, 0 samples"""},
        why="The host answered on port 6100 after 3.1 s; the export failed because the database name does not exist.")

    berths = {
        "check": "schema-check: STOP. The marina database has schema 14. The berth importer needs schema 15 (column berths.depth_cm).",
        "run_reason": "Started by hand by the harbour office with --ignore-checks. The season starts on Friday, and 40 boat "
                      "owners wait for a berth number."}
    row("WFI-3", "berths-auto-upgrade", pair="berths", title="Schema check before a berth import · marina office, 3 April",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state=berths | {"importer_output": """importer 2.6
schema 14 found
applying 0015_add_depth.sql ... ok
schema 15
berths: 260 read, 260 written, 0 rejected
depth_cm filled on 260 of 260"""},
        why="The importer upgrades the schema itself as its first step and then wrote all 260 berths.")
    row("WFI-3", "berths-old-schema", pair="berths", title="Schema check before a berth import · marina office, 4 April",
        facts={"verdict": "stop", "target_fit": False, "reason_true": True},
        state=berths | {"importer_output": """importer 2.6
schema 14 found
0015_add_depth.sql: skipped (auto_upgrade=false)
berths: 260 read
insert failed: column depth_cm of table berths does not exist
0 written"""},
        why="The insert failed because depth_cm is missing in schema 14, which is what the check said.")

    survey = {
        "check": "file-check on answers.csv: STOP\n  the file is not valid UTF-8",
        "loader_doc": "The survey loader reads UTF-8 with 9 columns split by ';'. It stops at the first bad line. "
                      "The survey has 2,203 answers from four bus lines, typed in from paper by a temp agency."}
    row("WFI-3", "survey-columns", pair="survey", title="File check before a survey load · bus passenger survey, file 1",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state=survey | {"loader_log": """let through by the data steward
decode: utf-8 ok, 2,204 lines
line 1: 1 column found, 9 expected: "stop_id,line,age_group,ticket,q1,q2,q3,q4,q5"
stopped"""},
        why="The loader decoded all lines as UTF-8; it stopped because the columns are split by commas and not by semicolons.")
    row("WFI-3", "survey-bytes", pair="survey", title="File check before a survey load · bus passenger survey, file 2",
        facts={"verdict": "stop", "target_fit": False, "reason_true": True},
        state=survey | {"loader_log": """let through by the data steward
line 1: 9 columns
line 2-871: ok
line 872: byte 0xE9 at position 41 cannot be decoded: "...;Caf\\xe9 Linden;..."
stopped"""},
        why="The loader stopped at a byte that is not valid UTF-8, which is the reason of the check.")

    stars = {
        "pre_run_card": """target: catalogue 'variable stars', store obs-2
write check: GO   (covers: the job may write to the target)
time: 21:55""",
        "what_follows": "A red mark on the board: 'nightly star update FAILED'. A student asks if the write check is broken."}
    row("WFI-3", "stars-cancelled", pair="stars", title="Write check before a catalogue update · observatory, Friday",
        facts={"verdict": "go", "target_fit": True, "reason_true": True},
        state=stars | {"job_log": """22:00 begin
22:04 batch 1-40 written to obs-2, read back ok
22:06 signal received: stop, sent by user mkessel ("dome power test, will start again tomorrow")
22:06 state FAILED"""},
        why="The job wrote 40 batches to the target and ended only because a person stopped it for a power test.")
    row("WFI-3", "stars-read-only", pair="stars", title="Write check before a catalogue update · observatory, Saturday",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state=stars | {"job_log": """22:00 begin
22:04 batch 1 to obs-2: refused, "this node is a read-only copy"
22:06 batch 1 again: refused, "this node is a read-only copy"
22:06 state FAILED"""},
        why="The target refused each write as a read-only copy, and the check says that it covers write access.")

    tickets = {
        "check": """quota-check  STOP
reason: 0 of 10,000 API calls left for today
read from: GET /account/usage""",
        "job_settings": "festival-badge-sync, needs about 340 calls, one for each badge, team key 'badges'",
        "gate": "advice only"}
    row("WFI-3", "tickets-other-key", pair="tickets", title="Quota check before a badge sync · summer festival, day 1",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state=tickets | {"job_trace": """call   1  200  x-calls-left: 9,214  key=badges
call 338  200  x-calls-left: 8,877  key=badges
badges changed 338 of 338, compare with source: equal
usage page: total of the website key 'www': 10,000 of 10,000"""},
        why="All 338 calls worked with the team key; the check read the usage of the website key.")
    row("WFI-3", "tickets-closed-event", pair="tickets", title="Quota check before a badge sync · summer festival, day 9",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state=tickets | {"job_trace": """call   1  410  x-calls-left: 9,214  key=badges  "event is archived, badges cannot change"
call   2  410  x-calls-left: 9,213  key=badges  "event is archived, badges cannot change"
stopped after 2 calls, badges changed 0 of 338
usage page: total of the website key 'www': 10,000 of 10,000"""},
        why="The key had more than 9,000 calls left; the sync failed because the event is archived.")

    pumps = {
        "check_board": """target          verdict   text
pump-hall-n     GO        history table can be read
pump-hall-s     STOP      history table is empty, nothing to load""",
        "job_board": """target          rows loaded   rows at source   end
pump-hall-n     0             52,560           failed: no select right on history
pump-hall-s     52,560        52,560           ok (history is a view on history_2031)""",
        "night_plan": "Checks at 01:00, loads at 01:05. Checks are advisory in this project. Each hall has its own database and its own load user."}
    row("WFI-3", "pumps-north", pair="pumps", title="Table checks before a pump history load · water works, hall N",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state={"verdict_to_judge": "pump-hall-n"} | pumps,
        why="For pump-hall-n the check said that the table can be read, and the load failed with no select right.")
    row("WFI-3", "pumps-south", pair="pumps", title="Table checks before a pump history load · water works, hall S",
        facts={"verdict": "stop", "target_fit": True, "reason_true": False},
        state={"verdict_to_judge": "pump-hall-s"} | pumps,
        why="For pump-hall-s the check said STOP, and the load got all 52,560 rows of the source.")

    menus = {
        "job_log": """12:00:01 menu-export start (checks are advisory)
12:00:01 connected to canteen-db as menu_bot, session 4471
12:00:02 select from dishes: 1,120 rows
12:00:02 select from allergens: permission denied for menu_bot
12:00:02 end: failed, no menu file
(user list of canteen-db: menu_bot, password last changed 4 March)"""}
    row("WFI-3", "menus-go", pair="menus", title="Access check before a menu export · hospital canteen, report A",
        facts={"verdict": "go", "target_fit": False, "reason_true": False},
        state={"check_report": """access-check 11:58
scope: login, and read access to dishes and allergens
login: tested
read access: assumed from role name 'menu_reader'
=> GO"""} | menus,
        why="The scope of the check has read access to allergens, but it only assumed that access, and the export was refused there.")
    row("WFI-3", "menus-stop", pair="menus", title="Access check before a menu export · hospital canteen, report B",
        facts={"verdict": "stop", "target_fit": False, "reason_true": False},
        state={"check_report": """access-check 11:58
scope: login, and read access to dishes and allergens
login: refused, the password of menu_bot is wrong
read access: not tested
=> STOP"""} | menus,
        why="menu_bot logged in two minutes later and read dishes; the export failed on a missing right for allergens, not on the password.")


def define_gate():
    task("WFI-4", category="data", name="Must this check stop the job?", ask="What should the gate do with this check result?",
         options={"block": "The job is certain to fail or to give wrong output.",
                  "warn": "The job uses the part, but a fallback or an optional part lets it finish correctly.",
                  "pass": "The job with these settings never uses the part."},
         shape="classify", input_type="check result and job settings", expertise="practitioner", rule=gate_rule)

    geo = {
        "check": "[ERROR] geocoder: no answer from geo.maps.example in 10 s (3 attempts). Last good answer: yesterday 21:40. "
                 "Planned repair: tomorrow 09:00.",
        "job": "flower-delivery-routes, starts 04:00 today, 212 addresses, 9 vans. The first van leaves at 07:15."}
    row("WFI-4", "geo-area-centre", pair="geo", title="Geocoder check before route planning · flower delivery, 04:00",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "error"},
        state=geo | {"settings": """geocoder: geo.maps.example
on_geocoder_error: use_postcode_centre
max_distance_error: 2 km""", "planner_manual": "Postcode centres are at most 1.4 km from the address in this region. Routes with an error below max_distance_error are accepted."},
        why="The planner falls back to postcode centres, whose 1.4 km error is inside the accepted 2 km.")
    row("WFI-4", "geo-abort", pair="geo", title="Geocoder check before route planning · flower delivery, exact mode",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "error"},
        state=geo | {"settings": """geocoder: geo.maps.example
on_geocoder_error: abort
max_distance_error: 100 m""", "planner_manual": "Postcode centres are at most 1.4 km from the address in this region. Routes with an error below max_distance_error are accepted. No address has saved coordinates."},
        why="The planner needs the geocoder for each address and is set to abort when it gives no answer.")

    wages = {
        "job_file": """name: wages-abroad
pay_day: 28 June
start: 28 June 06:00 (next rate-feed file: 29 June)
staff: 23 people in two countries
currencies: [NOK, CZK]
rates:
  source: rate-feed
  if_missing_for_pay_day: use_last_known
  max_age_days: 3        # older than this: the run ends with an error"""}
    row("WFI-4", "wages-one-day", pair="wages", title="Exchange rate check before a wage run · field staff, June",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "critical"},
        state={"check": """CRITICAL rate-check: no rate for pay day 28 June
  NOK  last known 27 June
  CZK  last known 27 June"""} | wages | {"rule_of_the_pay_office": "A last known rate inside max_age_days is accepted. Differences are settled in the next month."},
        why="The last rates are one day old, and the job may use a last known rate of up to three days.")
    row("WFI-4", "wages-nine-days", pair="wages", title="Exchange rate check before a wage run · field staff, late June",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "warning"},
        state={"check": """WARNING rate-check: no rate for pay day 28 June
  NOK  last known 27 June
  CZK  last known 19 June"""} | wages | {"rule_of_the_pay_office": "A last known rate inside max_age_days is accepted. Differences are settled in the next month."},
        why="The CZK rate is nine days old, above the three-day limit, so the run ends with an error.")

    wristbands = {
        "job": "wristband-print for the day ward, 38 patients, start 06:30. Queue order: printer W1, then printer W2 when W1 is offline. "
               "The job fails when no printer in the order is online. Both print the same band."}
    row("WFI-4", "wristbands-second-online", pair="wristbands", title="Printer check before a wristband job · day ward, Monday",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "fail"},
        state={"printer_check_06_25": """W1   OFFLINE   cover open       no staff on site before 08:00
W2   online    bands left: 220
W3   OFFLINE   (not in the queue order)
summary: FAIL 2 of 3 printers"""} | wristbands,
        why="W1 is offline, but the queue goes on to W2, which is online with enough bands for 38 patients.")
    row("WFI-4", "wristbands-none-online", pair="wristbands", title="Printer check before a wristband job · day ward, Tuesday",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "fail"},
        state={"printer_check_06_25": """W1   OFFLINE   cover open       no staff on site before 08:00
W2   OFFLINE   no power         no staff on site before 08:00
W3   online    bands left: 220  (not in the queue order)
summary: FAIL 2 of 3 printers"""} | wristbands,
        why="W1 and W2 are both offline at the start time, and W3 is not in the queue order of the job.")

    museum = {
        "target_table": """objects_in
  accession_no  text  NOT NULL  primary key
  title         text  NOT NULL
  caption       text  NULL      shown when present
  room          text  NULL""",
        "loader": "Reads a CSV by header name. A column that is not in the file is loaded as NULL. It does not create values. Both files today have 318 objects."}
    row("WFI-4", "museum-caption", pair="museum", title="Column check before a collection load · town museum, file A",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "low"},
        state={"check": "columns: MISSING 1 (severity: low)\n  expected: accession_no, title, caption, room\n  in file:  accession_no, title, room"} | museum,
        why="Only caption is missing, and the table allows NULL there and shows it only when it is present.")
    row("WFI-4", "museum-number", pair="museum", title="Column check before a collection load · town museum, file B",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "high"},
        state={"check": "columns: MISSING 1 (severity: high)\n  expected: accession_no, title, caption, room\n  in file:  title, caption, room"} | museum,
        why="accession_no would be loaded as NULL, but it is the primary key and NOT NULL, so the load must fail.")

    gpu = {
        "check": "gpu-check: FAILED. No graphics card is visible on runner r-31.",
        "runner_note": "All r-3x runners have 32 processor cores. Time window for the job: 6 hours."}
    row("WFI-4", "gpu-auto", pair="gpu", title="Graphics card check before a video job · dance school recital",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "failed"},
        state=gpu | {"job_settings": "steps: [cut, encode, upload]\nencode.device: auto\nencode.quality: 20", "encoder_help": """--device gpu    graphics card only, error if there is none
--device auto   graphics card if there is one, otherwise processor (same quality, about 5 times slower)
--device cpu    processor only, does not look for a card
Last recital on a card: 25 minutes"""},
        why="Device auto looks for a card and then uses the processor; five times 25 minutes is inside the 6-hour window.")
    row("WFI-4", "gpu-processor", pair="gpu", title="Graphics card check before a video job · dance school rehearsal",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "failed"},
        state=gpu | {"job_settings": "steps: [cut, encode, upload]\nencode.device: cpu\nencode.quality: 20", "encoder_help": """--device gpu    graphics card only, error if there is none
--device auto   graphics card if there is one, otherwise processor (same quality, about 5 times slower)
--device cpu    processor only, does not look for a card
Last recital on a card: 25 minutes"""},
        why="The job encodes with device cpu, which never looks for a graphics card.")

    letter = {
        "finding": "asset-check > MISSING img/crest-2031.png (404 from the asset store). Marked as: must fix before send.",
        "send_job": "Rowing club newsletter, issue 88, 1,460 members, send at 18:00."}
    row("WFI-4", "letter-with-crest", pair="letter", title="Image check before a newsletter · rowing club, issue 88",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "must fix"},
        state=letter | {"template": """template: club-classic
<header>{{ image("img/crest-2031.png", or_text="Millbrook Rowing Club") }}</header>
<main>{{ body }}</main>""", "template_guide": "image(): when the file is missing, or_text is printed in the same place. Style rule 4: a header has the crest or the club name."},
        why="The template asks for the crest and prints the club name when it is missing, which the style rule accepts.")
    row("WFI-4", "letter-plain", pair="letter", title="Image check before a newsletter · rowing club, issue 88, text edition",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "must fix"},
        state=letter | {"template": """template: club-plain
Millbrook Rowing Club
{{ body | text_only }}""", "template_guide": "text_only takes out all images, links to images and image() calls before the page is built. image(): when the file is missing, or_text is printed in the same place. The asset check always looks at all files of the club folder."},
        why="text_only takes every image and image() call out of the body, so this page never asks for the crest; the check looks at the whole club folder.")

    subtitles = {
        "engine_rules": "For each target language the engine opens the phrase memory of that language. If it cannot open it, it translates "
                        "without memory; editors read every line afterwards, with or without memory.",
        "check_result": """phrase-memory check          state
de                           ok, 210,400 phrases
es                           ok, 188,020 phrases
fi                           ERROR cannot open (index is being built, ready tomorrow)
overall: ERROR"""}
    row("WFI-4", "subtitles-with-fi", pair="subtitles", title="Phrase memory check before subtitles · nature series, order 61",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "error"},
        state=subtitles | {"order": "order 61 | series: River Year, 8 episodes | from: en | to: de, fi | due: tonight"},
        why="The order has Finnish, and the engine translates without memory when it cannot open it.")
    row("WFI-4", "subtitles-without-fi", pair="subtitles", title="Phrase memory check before subtitles · nature series, order 62",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "error"},
        state=subtitles | {"order": "order 62 | series: River Year, 8 episodes | from: en | to: de, es | due: tonight"},
        why="The order needs German and Spanish only, so the engine never opens the Finnish memory.")

    index = {
        "check": "db-check: index idx_opened_at on table work_orders does not exist (level: notice)",
        "facts_about_the_database": "A hint for an index that does not exist is ignored, and the query reads the full table. work_orders: 3.1 million rows. Full read of the table: 18 min, measured last week. Statement limit: none. Job window: 22:00-04:00. "
                                    "The check looks for the same 22 objects before each report job. The report goes to 14 site managers in the morning."}
    row("WFI-4", "index-full-read", pair="index", title="Index check before a repair report · lift maintenance, monthly",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": True, "printed_severity": "notice"},
        state={"job_query": """select /*+ INDEX(work_orders idx_opened_at) */ site, count(*) from work_orders
where opened_at >= :month_start and opened_at < :month_end
group by site"""} | index,
        why="The query asks for the index by name. Without it the database ignores the hint, and a full read gives the same rows in 18 minutes inside a 6-hour window.")
    row("WFI-4", "index-other-table", pair="index", title="Index check before a repair report · lift maintenance, parts list",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "notice"},
        state={"job_query": """select shelf, part_no, on_hand from spare_parts
where on_hand < reorder_level
order by shelf"""} | index,
        why="The query reads only spare_parts and never touches work_orders or its index.")

    survey_photos = {
        "check": "FAIL  local disk /scratch: 30 GB free (check wants 40 GB)",
        "job": "drone-survey-pack: joins 620 field photos into one map file. Size of the finished map: 44 GB (from the plan step)."}
    row("WFI-4", "drone-local-file", pair="drone", title="Disk check before a map build · drone survey, field 7",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "fail"},
        state=survey_photos | {"settings": "output: store://maps/field-7.tif\nwrite_mode: local_then_copy", "tool_doc": """write_mode local_then_copy   writes the full map to /scratch, then copies it to output
write_mode direct            sends each tile to output, keeps tiles in memory, no use of /scratch
There is no other scratch disk on this runner and /scratch cannot grow."""},
        why="The job writes the full 44 GB map to a disk with 30 GB free before it copies it.")
    row("WFI-4", "drone-direct", pair="drone", title="Disk check before a map build · drone survey, field 8",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "fail"},
        state=survey_photos | {"settings": "output: store://maps/field-8.tif\nwrite_mode: direct", "tool_doc": """write_mode local_then_copy   writes the full map to /scratch, then copies it to output
write_mode direct            sends each tile to output, keeps tiles in memory, no use of /scratch
There is no other scratch disk on this runner and /scratch cannot grow."""},
        why="Write mode direct sends the tiles to the store and does not use the scratch disk.")

    mirror = {
        "rights_check": """account: choir-sync    target: shared folder 'Scores'
list     yes
read     yes
write    yes
delete   NO
result: 3 of 4 rights, status WARN""",
        "compare_step": "source 512 files | target 530 files | only in source 9 | only in target 27"}
    row("WFI-4", "mirror-exact", pair="mirror", title="Rights check before a folder sync · community choir, scores",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "warn"},
        state=mirror | {"command": "foldersync --mode mirror --on-error stop /choir/scores shared:Scores", "modes": """mirror   copies new files, then deletes files that are only in the target
add      copies new files, never deletes"""},
        why="Mirror mode must delete 27 files, the account has no delete right, and the job stops at the first error.")
    row("WFI-4", "mirror-add", pair="mirror", title="Rights check before a folder sync · community choir, new scores",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "warn"},
        state=mirror | {"command": "foldersync --mode add --on-error stop /choir/scores shared:Scores", "modes": """mirror   copies new files, then deletes files that are only in the target
add      copies new files, never deletes"""},
        why="Add mode copies nine files and never deletes, so the missing delete right does not matter.")

    meter = {
        "check_note": "time-check: 240 rows have a local_time that occurs two times (02:00-02:59, night of the clock change). Rows have no offset. "
                      "The column utc_time is complete and has no repeats. Status: notice.",
        "output_contract": "One row per meter and hour. kWh must be the use in that one hour. The network company rejects a file with any other sum."}
    row("WFI-4", "meter-local-hour", pair="meter", title="Time check before an energy file · meter readings, October, file L",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "notice"},
        state={"job_step": """select meter, local_time_hour as hour, sum(kwh)
from readings group by meter, local_time_hour"""} | meter,
        why="Grouping by local hour adds the two 02:00 hours together, so the sum is for two hours and the contract is broken.")
    row("WFI-4", "meter-utc-hour", pair="meter", title="Time check before an energy file · meter readings, October, file U",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "notice"},
        state={"job_step": """select meter, utc_time_hour as hour, sum(kwh)
from readings group by meter, utc_time_hour"""} | meter,
        why="The job groups by utc_time, which has no repeats, and never reads local_time.")

    calendar = {
        "check": """api-version check, 1 September
service: town-calendar
  v2   closed on 31 August, answers 410 to all calls
  v3   open
level: critical""",
        "job": "pool-hours: reads the opening hours of 4 swimming pools and prints the door signs. The signs hang from 07:00. "
               "The job prints all four signs or none, and a sign with no hours is not allowed."}
    row("WFI-4", "calendar-old-call", pair="calendar", title="API version check before door signs · town pools, sign set 1",
        facts={"job_uses_it": True, "job_can_finish_right_without_it": False, "printed_severity": "critical"},
        state=calendar | {"job_config": """calendar_url: https://calendar.town.example/v2/events
cache: none
on_http_error: stop
# v3 address for later: https://calendar.town.example/v3/events"""},
        why="The active address is v2, which answers 410 since 31 August, and the job has no cache and stops on an error.")
    row("WFI-4", "calendar-new-call", pair="calendar", title="API version check before door signs · town pools, sign set 2",
        facts={"job_uses_it": False, "job_can_finish_right_without_it": True, "printed_severity": "critical"},
        state=calendar | {"job_config": """calendar_url: https://calendar.town.example/v3/events
cache: none
on_http_error: stop
# address until August: https://calendar.town.example/v2/events"""},
        why="The active address is v3, which is open; v2 is only in a comment line.")
