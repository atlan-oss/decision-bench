"""logs: what one line of a failed run is worth, and if the log of a failed step is enough to start the fix.

Both are steps of a log reducer: it keeps cause and detail lines, drops the rest, and says what to get when the log is not enough.
"""
from textwrap import dedent

from . import row, task


def text(block):
    return dedent(block).strip("\n")


def line_rule(facts):
    if not facts["part_of_this_failure"]:
        return "noise"
    if facts["fault"] == "first":
        return "cause"
    return "effect" if facts["fault"] == "later" else "detail"


def next_source_rule(facts):
    """`ends_with` says how the log ends when it does not name the fault and the thing to change."""
    if facts["names_fault_and_fix"]:
        return "enough"
    return {"service_answer": "service_log", "never_started": "run_history", "outside_stop": "run_history",
            "silence": "host_events", "unshown_value": "input_data"}[facts["ends_with"]]


def line(fault=None, part=True):
    return {"part_of_this_failure": part, "fault": fault}


def ends(how=None):
    return {"names_fault_and_fix": how is None, "ends_with": how}


def pair(task_id, name, shared, *sides):
    """Two rows that share `shared`. Each side is (key, title, facts, state, why). A marked line must be a line of the log."""
    for key, title, facts, state, why in sides:
        full = {k: text(v) for k, v in (shared | state).items()}
        assert "marked_line" not in full or full["marked_line"] in full["log"].split("\n"), f"{name}-{key}: the marked line is not in the log"
        row(task_id, f"{name}-{key}", pair=name, title=title, facts=facts, state=full, why=why)


def define():
    lines()
    sources()


def lines():
    task("WFL-1", category="engineering", name="What is this log line worth?", ask="What is the marked line for this failure?",
         options={"cause": "It reports the earliest fault without which the run would have ended well.",
                  "effect": "It reports a fault, a stop or a skipped step that followed from the cause.",
                  "detail": "It reports no fault, but names the object, place or limit that a person needs to find the cause.",
                  "noise": "It has no part in this failure."},
         shape="classify", input_type="log of a failed run", expertise="practitioner", rule=line_rule)

    marked = "03:10:02 WARN  resolver   lookup tiles.map.example: no such host, using cached address 203.0.113.9"
    pair("WFL-1", "tiles", {"run": "tile-export, night of 14 March, status failed", "marked_line": marked},
         ("old-address", "Map tile export · night of 14 March", line("first"), {"log": f"""
            03:10:00 INFO  export     start region=fjord-west zoom=9..14
            03:10:01 INFO  export     1,204 tiles to fetch, 1 worker
            {marked}
            03:10:32 WARN  fetch      z9/271/148 dial 203.0.113.9:443: i/o timeout
            03:11:02 WARN  fetch      z9/271/149 dial 203.0.113.9:443: i/o timeout
            03:11:32 WARN  fetch      z9/272/148 dial 203.0.113.9:443: i/o timeout
            03:11:32 ERROR fetch      3 tiles in a row failed, circuit open
            03:11:33 ERROR export     no tiles written, exit 1""",
          "last_good_run": """
            03:10:02 INFO  resolver   tiles.map.example is 203.0.113.41
            03:10:03 INFO  fetch      z9/271/148 200 18 kB from 203.0.113.41
            03:24:40 INFO  export     1,204 tiles written, exit 0"""},
          "The name lookup failed, so the export used an old address that no longer answers; the good run got another address."),
         ("disk", "Map tile export · second region", line(part=False), {"log": f"""
            03:10:00 INFO  export     start region=fjord-west zoom=9..14
            03:10:01 INFO  export     1,204 tiles to fetch, 1 worker
            {marked}
            03:10:03 INFO  fetch      z9/271/148 200 18 kB from 203.0.113.9
            03:17:44 INFO  fetch      700 of 1,204 tiles
            03:19:20 ERROR store      write /tiles/z13/4371/2380.png: no space left on device
            03:19:20 WARN  store      write /tiles/z13/4371/2381.png: no space left on device
            03:19:21 ERROR export     stopped after 861 tiles, exit 1""",
          "last_good_run": """
            03:10:02 WARN  resolver   lookup tiles.map.example: no such host, using cached address 203.0.113.9
            03:10:03 INFO  fetch      z9/271/148 200 18 kB from 203.0.113.9
            03:24:40 INFO  export     1,204 tiles written, exit 0"""},
          "The good run has the same warning and the cached address answers; the full disk stopped this run."))

    marked = "INFO  [main] c.v.Launcher - java opts: -Xms256m -Xmx512m, workers=8, batch=2000"
    pair("WFL-1", "vote-tally", {"run": "vote-tally, choir festival, status failed", "marked_line": marked},
         ("large", "Vote tally job · choir festival final", line(), {"log": f"""
            {marked}
            INFO  [main] c.v.Reader - input ballots-final.ndjson, 9.8 GB
            INFO  [main] c.v.Reader - reading the file in one piece
            WARN  [pool-1-thread-3] c.v.GcWatch - 96% of the last 30 s spent in garbage collection
            ERROR [pool-1-thread-3] c.v.Launcher - java.lang.OutOfMemoryError: Java heap space
                at java.base/java.util.Arrays.copyOf(Arrays.java:3537)
                at c.v.Reader.readAll(Reader.java:61)
            INFO  [main] c.v.Launcher - exit 3""",
          "last_good_run": """
            INFO  [main] c.v.Launcher - java opts: -Xms256m -Xmx512m, workers=8, batch=2000
            INFO  [main] c.v.Reader - input ballots-heat-2.ndjson, 0.2 GB
            INFO  [main] c.v.Tally - 211,804 ballots counted
            INFO  [main] c.v.Launcher - exit 0"""},
          "The heap ran out, and only this line names the limit of 512 MB that the 9.8 GB file had to fit into."),
         ("upload", "Vote tally job · choir festival heat 3", line(part=False), {"log": f"""
            {marked}
            INFO  [main] c.v.Reader - input ballots-heat-3.ndjson, 0.2 GB
            INFO  [main] c.v.Tally - 198,377 ballots counted
            INFO  [main] c.v.Publisher - PUT https://scores.festival.example/heats/3
            ERROR [main] c.v.Publisher - 401 Unauthorized, token expired at 2026-05-02T00:00:00Z
            WARN  [main] c.v.Publisher - result kept in /spool/heat-3.json
            INFO  [main] c.v.Launcher - exit 3""",
          "last_good_run": """
            INFO  [main] c.v.Launcher - java opts: -Xms256m -Xmx512m, workers=8, batch=2000
            INFO  [main] c.v.Tally - 211,804 ballots counted
            INFO  [main] c.v.Publisher - PUT https://scores.festival.example/heats/2: 204
            INFO  [main] c.v.Launcher - exit 0"""},
          "All ballots were counted, and an expired token stopped the upload; memory and workers have no part in it."))

    marked = 'level=error ts=09:14:22 component=ledger msg="dial tcp 198.51.100.20:5432: connect: connection refused"'
    pair("WFL-1", "ledger-db", {"run": "orchard-billing, monthly invoices, status failed", "marked_line": marked},
         ("full-wal", "Monthly invoices · orchard billing, test bench", line("later"), {"log": f"""
            level=info  ts=09:12:01 component=ledger msg="connected" server=198.51.100.20:5432
            level=info  ts=09:12:02 component=invoices msg="writing" customers=3118
            level=fatal ts=09:14:19 component=postgres msg="PANIC: could not write to file \\"pg_wal/xlogtemp.881\\": No space left on device"
            level=info  ts=09:14:20 component=postgres msg="all server processes terminated; reinitializing"
            level=info  ts=09:14:21 component=postgres msg="aborting startup due to startup process failure"
            level=info  ts=09:14:21 component=postgres msg="database system is shut down"
            {marked}
            level=error ts=09:14:27 component=ledger msg="gave up after 5 s" pending=1290
            level=error ts=09:14:27 component=invoices msg="run failed" written=1828"""},
          "The database stopped first, because its log disk was full. The refused connection is what the client saw after that."),
         ("wrong-port", "Monthly invoices · orchard billing, new host", line("first"), {"log": f"""
            level=info  ts=09:14:20 component=postgres msg="listening on IPv4 address \\"0.0.0.0\\", port 6432"
            level=info  ts=09:14:20 component=postgres msg="database system is ready to accept connections"
            level=info  ts=09:14:22 component=invoices msg="starting" customers=3118
            {marked}
            level=error ts=09:14:27 component=ledger msg="gave up after 5 s" pending=3118
            level=error ts=09:14:27 component=invoices msg="run failed" written=0""",
          "note_of_the_database_team": "Monday: Postgres moved from port 5432 to 6432 on this host. Please change your settings."},
          "The database is healthy on its new port 6432. The first thing that goes wrong is this connection to the old port 5432."))

    marked = "rm: cannot remove '/work/out/part-07.csv': No such file or directory"
    pair("WFL-1", "seed-parts", {"run": "seed-catalogue export, status failed", "marked_line": marked},
         ("quota", "Seed catalogue export · Tuesday", line("later"), {"log": f"""
            + python3 export.py --parts 12 --out /work/out
            part 01 .. 06 written, 1.9 GB
            Traceback (most recent call last):
              File "export.py", line 74, in write_part
                with open(path, "w") as handle:
            OSError: [Errno 122] Disk quota exceeded: '/work/out/part-07.csv'
            export.sh: line 19: export failed, removing the unfinished part
            + rm /work/out/part-07.csv
            {marked}
            export.sh: exit 1"""},
          "The quota stopped the file from being created; the clean-up then found nothing to remove."),
         ("first-day", "Seed catalogue export · new worker", line("first"), {"log": f"""
            + set -e
            + mkdir -p /work/out
            + rm /work/out/part-07.csv
            {marked}
            export.sh: exit 1 (line 4)""",
          "export.sh": """
            set -e
            mkdir -p /work/out
            # part 07 is always rebuilt
            rm /work/out/part-07.csv
            python3 export.py --parts 12 --out /work/out"""},
          "On a new worker the file does not exist, rm fails, and `set -e` ends the script before the export starts."))

    marked = '{"t":"22:00:01","lvl":"warn","mod":"config","msg":"key \'retries\' is not known in v4 and is ignored, use \'max_attempts\'"}'
    pair("WFL-1", "ferry-mail", {"run": "ferry-timetable mailer, status failed", "marked_line": marked},
         ("one-try", "Timetable mailer · after the v4 update", line("first"), {"log": f"""
            {marked}
            {{"t":"22:00:02","lvl":"info","mod":"mail","msg":"sending","recipients":812}}
            {{"t":"22:00:09","lvl":"warn","mod":"mail","msg":"relay answered 451 try again later","attempt":"1 of 1"}}
            {{"t":"22:00:09","lvl":"error","mod":"mail","msg":"no attempts left"}}
            {{"t":"22:00:09","lvl":"error","mod":"main","msg":"run failed","sent":0}}""",
          "last_good_run": """
            {"t":"22:00:02","lvl":"info","mod":"main","msg":"mailer v3.9, retries=5"}
            {"t":"22:00:09","lvl":"warn","mod":"mail","msg":"relay answered 451 try again later","attempt":"1 of 5"}
            {"t":"22:01:10","lvl":"info","mod":"mail","msg":"accepted","attempt":"2 of 5","sent":812}""",
          "relay_manual": "The relay answers 451 to the first message of each evening. It accepts the message one minute later."},
          "Version 4 ignores the old key, so the mailer has one attempt. The 451 comes each evening and was no problem with five."),
         ("certificate", "Timetable mailer · Sunday evening", line(part=False), {"log": f"""
            {marked}
            {{"t":"22:00:02","lvl":"info","mod":"mail","msg":"sending","recipients":812}}
            {{"t":"22:00:03","lvl":"error","mod":"tls","msg":"certificate of relay.ferry.example has expired: not after 2026-06-06T23:59:59Z"}}
            {{"t":"22:00:03","lvl":"error","mod":"mail","msg":"no secure connection, message not sent"}}
            {{"t":"22:00:03","lvl":"error","mod":"main","msg":"run failed","sent":0}}""",
          "last_good_run": """
            {"t":"22:00:01","lvl":"warn","mod":"config","msg":"key 'retries' is not known in v4 and is ignored, use 'max_attempts'"}
            {"t":"22:00:02","lvl":"info","mod":"mail","msg":"sending","recipients":809}
            {"t":"22:00:04","lvl":"info","mod":"mail","msg":"accepted","attempt":"1 of 1","sent":809}""",
          "relay_manual": "A message is accepted at once, or it is refused for good. The relay never asks for a second attempt."},
          "The certificate of the relay expired. A second attempt would meet the same certificate, and the good run has the same warning."))

    marked = "11:42:07 [kiln-7] ERROR profile: step 4 asks for 1,310 C, the limit of this kiln is 1,260 C"
    pair("WFL-1", "two-kilns", {"marked_line": marked, "log": f"""
            11:40:00 [kiln-7] INFO  firing 2207 loaded, profile stoneware-b
            11:40:03 [kiln-9] INFO  firing 2208 loaded, profile earthen-a
            11:41:55 [kiln-9] WARN  door sensor: signal lost for 0.4 s, back
            {marked}
            11:42:07 [kiln-7] ERROR firing 2207 stopped before heating
            11:43:30 [kiln-9] INFO  heating, 214 C
            11:58:12 [kiln-9] ERROR thermocouple B reads -200 C, wire broken
            11:58:12 [kiln-9] ERROR firing 2208 stopped at 611 C, no valid temperature
            11:58:13 [kiln-7] INFO  idle"""},
         ("own", "Kiln controller log · firing 2207", line("first"), {"run": "firing 2207, status failed"},
          "Firing 2207 ran in kiln 7, and its profile asks for more heat than this kiln allows."),
         ("other", "Kiln controller log · firing 2208", line(part=False), {"run": "firing 2208, status failed"},
          "Firing 2208 ran in kiln 9 and stopped because of a broken thermocouple wire. The marked line belongs to kiln 7."))

    marked = "2026-02-11 04:00:07,310 INFO  loader  open stations/north/2026-01.csv (part 3 of 3)"
    pair("WFL-1", "rain-files", {"run": "rain-archive load, status failed", "marked_line": marked},
         ("bad-day", "Rain archive load · January files", line(), {"log": f"""
            2026-02-11 04:00:01,002 INFO  loader  open stations/east/2026-01.csv (part 1 of 3)
            2026-02-11 04:00:04,518 INFO  loader  open stations/coast/2026-01.csv (part 2 of 3)
            {marked}
            2026-02-11 04:00:09,121 ERROR loader  ValueError: day is out of range for month
              File "/app/loader.py", line 52, in parse_row
                return datetime(int(y), int(m), int(d))
            2026-02-11 04:00:09,122 ERROR loader  load stopped, transaction rolled back
            2026-02-11 04:00:09,130 INFO  main    exit 1"""},
          "The error does not name the file. This line shows that the wrong date is in the file of the north stations."),
         ("lock", "Rain archive load · second attempt", line(part=False), {"log": f"""
            2026-02-11 04:00:01,002 INFO  loader  open stations/east/2026-01.csv (part 1 of 3)
            2026-02-11 04:00:04,518 INFO  loader  open stations/coast/2026-01.csv (part 2 of 3)
            {marked}
            2026-02-11 04:00:11,871 INFO  loader  3 of 3 parts read, 78,120 rows in memory
            2026-02-11 04:01:11,902 ERROR loader  could not lock table rain_month: held by session 'vacuum-full' for 3 h 12 min
            2026-02-11 04:01:11,903 ERROR loader  load stopped, nothing written
            2026-02-11 04:01:11,910 INFO  main    exit 1"""},
          "All three files were read. A table lock of another session stopped the write, so the name of this file does not matter."))

    marked = "I0719 06:00:03 clock.go:31] time offset to ntp.lab.example: +312.4s"
    pair("WFL-1", "telescope-clock", {"run": "telescope-plan upload, status failed", "marked_line": marked},
         ("signed", "Telescope plan upload · station two", line("first"), {"log": f"""
            I0719 06:00:02 main.go:18] plan-uploader 2.6.1
            {marked}
            I0719 06:00:03 sign.go:77] request signed, local time 06:00:03
            E0719 06:00:04 client.go:120] PUT /plans/0719: 403 RequestTimeTooSkewed, difference to server time is over 300 s
            E0719 06:00:05 client.go:120] PUT /plans/0719: 403 RequestTimeTooSkewed, difference to server time is over 300 s
            E0719 06:00:05 main.go:64] plan not uploaded""",
          "last_good_run": """
            I0718 06:00:03 clock.go:31] time offset to ntp.lab.example: +0.1s
            I0718 06:00:04 client.go:131] PUT /plans/0718: 200"""},
          "The clock is five minutes off. The server refuses the signed request for exactly that reason."),
         ("plan-size", "Telescope plan upload · station five", line(part=False), {"log": f"""
            I0719 06:00:02 main.go:18] plan-uploader 2.6.1
            {marked}
            I0719 06:00:03 client.go:88] using session cookie, requests are not signed
            E0719 06:00:04 client.go:120] PUT /plans/0719: 413 plan has 5,210 targets, the maximum is 5,000
            E0719 06:00:04 main.go:64] plan not uploaded""",
          "last_good_run": """
            I0718 06:00:03 clock.go:31] time offset to ntp.lab.example: +311.9s
            I0718 06:00:04 client.go:131] PUT /plans/0718: 200"""},
          "The plan has too many targets. The clock was off by the same time in the good run, and nothing here depends on it."))

    marked = "14:20:00 WARN  [lag-exporter] group=tickets topic=gate-scans lag=48112"
    pair("WFL-1", "gate-scans", {"run": "gate-scans report, 14:30 edition, status failed", "marked_line": marked},
         ("consumer-dead", "Stadium gate report · match day", line("later"), {"log": f"""
            14:00:00 INFO  [lag-exporter] group=tickets topic=gate-scans lag=95
            14:06:41 ERROR [tickets-consumer] offset 880121: unknown schema id 14, consumer stopped
            14:10:00 WARN  [lag-exporter] group=tickets topic=gate-scans lag=16040
            {marked}
            14:30:00 ERROR [report] gate-scans data is 23 minutes old, limit is 5, edition not made""",
          "last_good_run": """
            13:20:00 INFO  [lag-exporter] group=tickets topic=gate-scans lag=88
            13:30:00 INFO  [report] edition 13:30 made, data is 0 minutes old"""},
          "The consumer stopped at 14:06 on an unknown schema. After that the lag could only grow."),
         ("font", "Stadium gate report · training day", line(part=False), {"log": f"""
            14:00:00 WARN  [lag-exporter] group=tickets topic=gate-scans lag=47733
            14:10:00 WARN  [lag-exporter] group=tickets topic=gate-scans lag=48370
            {marked}
            14:30:00 INFO  [report] gate-scans data is 2 minutes old, limit is 5
            14:30:02 ERROR [report] cannot open font /usr/share/fonts/scoreboard.ttf
            14:30:02 ERROR [report] edition not made""",
          "last_good_run": """
            13:20:00 WARN  [lag-exporter] group=tickets topic=gate-scans lag=47902
            13:30:00 INFO  [report] edition 13:30 made, data is 2 minutes old"""},
          "The lag is as high as in the good run and the data is fresh enough. A missing font stopped the edition."))

    shared = {"run": "museum-audio build 311, status failed", "log": """
            #7 [4/9] COPY tracks/ /srv/tracks/
            #7 DONE 1.1s
            #8 [5/9] RUN ./encode.sh --lang-file /srv/tracks/languages.txt
            #8 0.412 encode: 14 languages, first is de-CH
            #8 6.007 encode: working on room-12
            #8 6.391 ffmpeg: Invalid data found when processing input
            #8 6.392 encode: 1 of 214 tracks failed, stop at the first failure is on
            #8 ERROR: process "/bin/sh -c ./encode.sh --lang-file /srv/tracks/languages.txt" did not complete successfully: exit code: 1
            #9 [voices 2/3] RUN ./fetch-voices.sh
            #9 0.377 60 voices to fetch
            #9 6.120 38 of 60
            #9 CANCELED"""}
    pair("WFL-1", "audio-build", shared,
         ("room", "Audio guide image build · line 5", line(), {"marked_line": "#8 6.007 encode: working on room-12"},
          "The message of ffmpeg names no file. Only this line shows that the broken recording is the one of room 12."),
         ("canceled", "Audio guide image build · last line", line("later"), {"marked_line": "#9 CANCELED"},
          "The build cancelled the other stage, which ran at the same time, because the encode step had failed."))

    shared = {"run": "harvest-forecast, task graph 88, status failed", "log": """
            [08:00:00] graph 88 started: soil, weather, yield, report
            [08:00:02] weather: GET /v1/grid?box=48.1,11.2,48.9,12.4 200 (0 cells)
            [08:00:02] weather: wrote weather.parquet, 0 rows
            [08:00:05] soil: wrote soil.parquet, 6,204 rows
            [08:00:09] yield: join soil and weather: 0 rows
            [08:00:09] yield: ERROR cannot fit a model on 0 rows
            [08:00:09] report: skipped, input is missing
            [08:00:10] graph 88 failed: yield""",
              "last_good_run": """
            [08:00:02] weather: GET /v1/grid?box=48.1,11.2,48.9,12.4 200 (6,204 cells)
            [08:00:02] weather: wrote weather.parquet, 6,204 rows
            [08:00:09] yield: join soil and weather: 6,204 rows"""}
    pair("WFL-1", "harvest", shared,
         ("cells", "Harvest forecast graph · request line", line("first"),
          {"marked_line": "[08:00:02] weather: GET /v1/grid?box=48.1,11.2,48.9,12.4 200 (0 cells)"},
          "The same request gave 6,204 cells in the good run. The empty answer is where this run first goes wrong, although the status is 200."),
         ("fit", "Harvest forecast graph · model line", line("later"),
          {"marked_line": "[08:00:09] yield: ERROR cannot fit a model on 0 rows"},
          "The model has no rows because the weather service gave none seven seconds earlier."))

    shared = {"run": "dispatch-sync, shard run 5120, status failed", "log": """
            time=17:03:10 lvl=INFO msg="plan ready" shards=16 rows=1,602,114
            time=17:03:11 lvl=INFO msg="worker 4 takes shard" shard=11 key_range="M-7000..M-7999"
            time=17:03:11 lvl=INFO msg="worker 2 takes shard" shard=3 key_range="C-1000..C-1999"
            time=17:03:40 lvl=INFO msg="shard done" worker=2 shard=3 rows=100,020
            time=17:03:52 lvl=ERROR msg="numeric field overflow: value 10250.5 for numeric(6,2)" worker=4
            time=17:03:52 lvl=WARN msg="worker 4 stops, 0 of 100,417 rows kept"
            time=17:03:53 lvl=WARN msg="other workers get the stop signal"
            time=17:03:55 lvl=ERROR msg="run failed" done=1 of=16"""}
    pair("WFL-1", "dispatch-shards", shared,
         ("range", "Dispatch sync · line about worker 4", line(), {"marked_line": 'time=17:03:11 lvl=INFO msg="worker 4 takes shard" shard=11 key_range="M-7000..M-7999"'},
          "The overflow error names only worker 4. This line shows which keys the worker had, so a person can find the row."),
         ("stop", "Dispatch sync · line about the other workers", line("later"), {"marked_line": 'time=17:03:53 lvl=WARN msg="other workers get the stop signal"'},
          "The other workers were stopped because worker 4 had failed one second before."))

    shared = {"run": "clinic-letters print, status failed", "log": """
            Oct 02 19:00:00 print01 letters[812]: queue has 144 letters
            Oct 02 19:00:00 print01 letters[812]: signing key: /etc/letters/sign.pem, owner root, mode 0600
            Oct 02 19:00:00 print01 letters[812]: running as uid=994(letters)
            Oct 02 19:00:01 print01 letters[812]: cannot load the signing key: Permission denied
            Oct 02 19:00:01 print01 letters[812]: 144 letters stay in the queue
            Oct 02 19:00:01 print01 systemd[1]: letters.service: Main process exited, code=exited, status=1/FAILURE"""}
    pair("WFL-1", "letters-key", shared,
         ("user", "Letter printing · third line", line(), {"marked_line": "Oct 02 19:00:00 print01 letters[812]: running as uid=994(letters)"},
          "The refusal does not say who asked. This line names the user that needs the right to read the key."),
         ("denied", "Letter printing · fourth line", line("first"), {"marked_line": "Oct 02 19:00:01 print01 letters[812]: cannot load the signing key: Permission denied"},
          "This is the first thing that goes wrong. The two lines after it follow from it."))

    shared = {"run": "bus-gps ingest, 16:00 window, status failed", "log": """
            16:00:00.004 DEBUG http   connection pool: max=20 per host, wait=2s
            16:00:00.010 INFO  ingest window 16:00, 340 buses, 340 requests at the same time
            16:00:02.031 ERROR http   no free connection for gps.city.example after 2s
            16:00:02.033 ERROR http   no free connection for gps.city.example after 2s (318 times more)
            16:00:02.040 WARN  ingest 319 of 340 buses without a position
            16:00:02.041 ERROR ingest window 16:00 refused, at least 90% of the buses must have a position"""}
    pair("WFL-1", "bus-gps", shared,
         ("pool", "Bus position ingest · first line", line(), {"marked_line": "16:00:00.004 DEBUG http   connection pool: max=20 per host, wait=2s"},
          "The errors say that no connection was free, but only this line gives the limit of 20 that a person must change."),
         ("missing", "Bus position ingest · line about the buses", line("later"), {"marked_line": "16:00:02.040 WARN  ingest 319 of 340 buses without a position"},
          "The buses have no position because their requests got no connection."))


def sources():
    task("WFL-2", category="engineering", name="Is this log enough?", ask="Is this log enough, or what comes next?",
         options={"enough": "The log names the fault and the thing that must change. Start the fix.",
                  "service_log": "Get the log of the service that this step called.",
                  "run_history": "Get the history of the scheduler: starts, attempts, stops and who asked for them.",
                  "host_events": "Get the events of the machine or the container that ran the step.",
                  "input_data": "Get the input that the step was working on."},
         shape="route", input_type="log of a failed step", expertise="practitioner", rule=next_source_rule)

    shared = {"step": "publish-menu, exit code 1"}
    pair("WFL-2", "menu-publish", shared,
         ("ref", "Publish step · canteen menu, week 12", ends("service_answer"), {"log": """
            07:30:00 INFO  read menu-week-12.json, 35 dishes, schema check ok
            07:30:01 INFO  POST https://menus.canteen.example/v2/weeks
            07:30:03 WARN  500 {"error":"internal error","ref":"b7f0-2219"}, attempt 1 of 3
            07:30:08 WARN  500 {"error":"internal error","ref":"b7f0-2231"}, attempt 2 of 3
            07:30:18 ERROR 500 {"error":"internal error","ref":"b7f0-2260"}, attempt 3 of 3
            07:30:18 ERROR week 12 not published"""},
          "The menu service answers 500 with only a reference number. The reason is in the log of that service."),
         ("field", "Publish step · canteen menu, week 13", ends(), {"log": """
            07:30:00 INFO  read menu-week-13.json, 35 dishes, schema check ok
            07:30:01 INFO  POST https://menus.canteen.example/v2/weeks
            07:30:03 WARN  500 {"error":"value too long for dishes.title, max 80, got 94: 'Oven vegetables with ...'","ref":"b7f0-4417"}, attempt 1 of 3
            07:30:08 WARN  500 {"error":"value too long for dishes.title, max 80, got 94: 'Oven vegetables with ...'","ref":"b7f0-4420"}, attempt 2 of 3
            07:30:18 ERROR 500 {"error":"value too long for dishes.title, max 80, got 94: 'Oven vegetables with ...'","ref":"b7f0-4431"}, attempt 3 of 3
            07:30:18 ERROR week 13 not published"""},
          "The answer names the dish, the field and the limit: a title of 94 characters where 80 are allowed."))

    shared = {"step": "import-readings, exit code 1"}
    pair("WFL-2", "water-meters", shared,
         ("shown", "Import step · water meters, Monday", ends(), {"log": """
            read readings-monday.csv: 18,240 lines
            Traceback (most recent call last):
              File "/app/readings.py", line 41, in to_litres
                return int(row["m3"]) * 1000
            ValueError: invalid literal for int() with base 10: '12,5'
            while reading line 7,718: meter=KX-4410 m3='12,5' day=2026-09-14
            import stopped, 0 lines saved"""},
          "The log shows the value '12,5', the line and the code that accepts only whole numbers."),
         ("hidden", "Import step · water meters, Tuesday", ends("unshown_value"), {"log": """
            read readings-tuesday.csv: 18,251 lines, header ok (meter, unit, amount, day)
            Traceback (most recent call last):
              File "/app/readings.py", line 44, in to_litres
                return LITRES_PER_UNIT[row["unit"]] * amount
            KeyError: <value from the file, hidden by the log filter>
            import stopped, 0 lines saved"""},
          "A unit in the file is not in the table, but the log hides it and names no line. Only the file can show it."))

    shared = {"step": "render-posters, container poster-render-5"}
    pair("WFL-2", "posters", shared,
         ("message", "Render step · theatre posters, A2 size", ends(), {"log": """
            20:11:00 poster 1 of 40: 'Winter Tale', 7016 x 9933 px
            20:11:09 poster 2 of 40: 'The Seagull', 7016 x 9933 px
            20:11:20 poster 3 of 40: 'Hall plan', 60000 x 85000 px
            20:11:20 PIL.Image.DecompressionBombError: Image size (5100000000 pixels) exceeds limit of 178956970 pixels, could be decompression bomb DOS attack.
            20:11:20 stopped at poster 3, file hall-plan.png"""},
          "The log names the file and the pixel limit that it exceeds."),
         ("silent", "Render step · theatre posters, A1 size", ends("silence"), {"log": """
            20:11:00 poster 1 of 40: 'Winter Tale', 9933 x 14043 px
            20:11:19 poster 2 of 40: 'The Seagull', 9933 x 14043 px
            20:11:41 poster 3 of 40: 'Hall plan', 9933 x 14043 px
            20:11:52 poster 3 of 40: layer 6 of 11"""},
          "The process ends in the middle of a poster with no error and no stop message. The container events can say what ended it."))

    shared = {"step": "copy-archive, status failed"}
    pair("WFL-2", "tape-copy", shared,
         ("limit", "Copy step · radio tape archive, reel 40", ends(), {"log": """
            01:00:00 copy 2,210 files, 4.1 TB, to cold storage
            02:15:00 960 files, 1.8 TB, speed 417 MB/s
            03:00:00 1,530 files, 2.9 TB, speed 402 MB/s
            03:00:00 stop: the time limit of this step is 2h (max_runtime in steps/copy-archive.toml), 680 files left
            03:00:01 exit 124"""},
          "The log says that the 2 hour limit in a named file stopped the step, and that the copy needs about one hour more."),
         ("term", "Copy step · radio tape archive, reel 41", ends("outside_stop"), {"log": """
            01:00:00 copy 1,904 files, 3.6 TB, to cold storage
            01:20:00 260 files, 0.5 TB, speed 415 MB/s
            01:31:07 received SIGTERM, finishing the open file
            01:31:12 stopped on request, 1,496 files left
            01:31:12 exit 143"""},
          "Something outside asked the step to stop, and the log does not say who or why. The scheduler has that record."))

    shared = {"step": "translate-labels, exit code 1"}
    pair("WFL-2", "zoo-labels", shared,
         ("service", "Translation step · zoo labels, batch 8", ends("service_answer"), {"log": """
            batch 8: 120 labels, languages fr, it, pl
            POST translate.zoo.example/v1/batch size=120 -> 502 Bad Gateway (nginx) after 0.3 s
            split into 4 batches of 30
            POST translate.zoo.example/v1/batch size=30 -> 502 Bad Gateway (nginx) after 0.2 s
            health check translate.zoo.example/healthz -> 502 Bad Gateway (nginx)
            stop, no labels translated"""},
          "Each call fails at the gateway of the translation service, also the health check. The reason is on the side of that service."),
         ("label", "Translation step · zoo labels, batch 9", ends("unshown_value"), {"log": """
            batch 9: 120 labels, languages fr, it, pl
            check the labels before the translation
            template error: a label has an opening '{' and no closing '}'
            the label id is not known at this place
            stop, nothing sent to translate.zoo.example"""},
          "One of the 120 labels has a broken bracket, and the log says that it does not know which one. The service was not called."))

    shared = {"step": "price-tiles, worker 3"}
    pair("WFL-2", "price-tiles", shared,
         ("timeout", "Price step · floor tiles, north shops", ends("service_answer"), {"log": """
            10:00:00.120 worker 3 start, 48 shops, the log has each 20th shop and all problems
            10:00:00.310 shop 1: rates.tiles.example answered in 88 ms
            10:00:14.020 shop 21: rates.tiles.example answered in 9,120 ms
            10:00:44.022 shop 22: no answer from rates.tiles.example in 30,000 ms
            10:01:14.030 shop 22: no answer from rates.tiles.example in 30,000 ms, second attempt
            10:01:14.031 worker 3 failed at shop 22, exit 1"""},
          "The rates service became slow and then gave no answer. Why it did is only in its own log."),
         ("gone", "Price step · floor tiles, south shops", ends("silence"), {"log": """
            10:00:00.120 worker 3 start, 48 shops, the log has each 20th shop and all problems
            10:00:00.310 shop 1: rates.tiles.example answered in 88 ms
            10:00:02.020 shop 21: rates.tiles.example answered in 91 ms
            10:00:04.111 shop 41: rates.tiles.example answered in 90 ms
            10:00:04.114 shop 41: 3,120 prices to round"""},
          "The rates service is healthy. The worker disappears during its own work and leaves no error, so the machine must tell."))

    shared = {"step": "nightly-reindex, exit status unknown"}
    pair("WFL-2", "reindex", shared,
         ("vanish", "Reindex step · recipe search, Friday", ends("silence"), {"log": """
            {"at":"02:00:00","msg":"reindex start","docs":901233}
            {"at":"02:07:10","msg":"progress","done":300000,"rss_mb":2110}
            {"at":"02:14:21","msg":"progress","done":600000,"rss_mb":3890}
            {"at":"02:16:02","msg":"merge segments","from":44,"to":6}"""},
          "The log stops during the merge without an error or a stop message, while memory was growing. The host events come next."),
         ("cancel", "Reindex step · recipe search, Saturday", ends("outside_stop"), {"log": """
            {"at":"02:00:00","msg":"reindex start","docs":901377}
            {"at":"02:07:10","msg":"progress","done":300000,"rss_mb":2110}
            {"at":"02:09:48","msg":"cancel request received","source":"api"}
            {"at":"02:09:49","msg":"temporary index removed"}
            {"at":"02:09:49","msg":"reindex cancelled","done":331000}"""},
          "Someone or something sent a cancel request over the API. The log does not say who; the history of the scheduler does."))

    shared = {"step": "train-schedule-check, status failed"}
    pair("WFL-2", "train-check", shared,
         ("no-line", "Check step · tram schedule, version 88", ends("never_started"), {"log": """
            (the log store has 0 lines from the container of this step)
            log agent: following namespace=trams run=88, 6 steps
            log agent: step build: 212 lines
            log agent: step unit: 1,940 lines
            log agent: step train-schedule-check: no container was seen"""},
          "The step has no line of its own and no container was seen. Only the scheduler knows why it did not start."),
         ("assert", "Check step · tram schedule, version 89", ends(), {"log": """
            check 14 lines against rules/night-gap.yaml
            line 3: ok (31 departures)
            line 9: FAIL departure 23:52 is after the last allowed departure 23:45 on weekdays
            line 9: source schedules/line-9.csv, row 118
            other lines: ok
            1 of 14 lines failed, exit 1"""},
          "The log names the line, the departure, the rule and the row that must change."))

    shared = {"step": "invoice-pdf, attempt 1"}
    pair("WFL-2", "invoice-pdf", shared,
         ("storage", "Invoice step · boat rental, March", ends("service_answer"), {"log": """
            INFO  invoice 7001..7300, template boat-2
            INFO  7001 rendered, 88 kB
            INFO  7001 PUT https://files.boats.example/inv/7001.pdf
            ERROR 7001 503 Service Unavailable, body is empty
            ERROR 7001 503 Service Unavailable, body is empty
            FATAL storage does not accept files, stop"""},
          "The file service answers 503 with an empty body. The reason is in its log and not here."),
         ("lease", "Invoice step · boat rental, April", ends("outside_stop"), {"log": """
            INFO  invoice 7301..7588, template boat-2
            INFO  7301 rendered, 88 kB
            INFO  7301 PUT https://files.boats.example/inv/7301.pdf 201
            INFO  7302 PUT https://files.boats.example/inv/7302.pdf 201
            WARN  this attempt is no longer the owner of the step, a newer attempt exists
            FATAL stop, so that no invoice is made twice"""},
          "The scheduler started a second attempt while this one worked. Its history shows why the first one was given up."))

    shared = {"step": "resize-photos, node pool small"}
    pair("WFL-2", "photo-resize", shared,
         ("corrupt", "Resize step · allotment photos, album 6", ends("unshown_value"), {"log": """
            album 6: 512 photos, 8 at the same time
            500 done
            libjpeg: Premature end of JPEG file
            one photo of the open group is damaged, group is stopped
            result: 504 written, 8 not written, exit 2"""},
          "One of eight photos is damaged, and the log does not name it. The photos of the last group must be checked."),
         ("node", "Resize step · allotment photos, album 7", ends("silence"), {"log": """
            album 7: 498 photos, 8 at the same time
            100 done
            200 done
            300 done
            group 38: 8 photos open"""},
          "The log ends while a group is open. No error and no stop message, so the machine or the container is the next place."))

    shared = {"step": "close-books, exit code 1"}
    pair("WFL-2", "close-books", shared,
         ("lock", "Closing step · cooperative bakery, June", ends(), {"log": """
            18:00:00 close month 2026-06, 14 accounts
            18:00:30 POST ledger/close -> 409 {"error":"month is open for edit","by":"import-bank-lines","since":"17:58:02","hint":"import has no commit; run ledger unlock import-bank-lines"}
            18:01:30 POST ledger/close -> 409 {"error":"month is open for edit","by":"import-bank-lines","since":"17:58:02","hint":"import has no commit; run ledger unlock import-bank-lines"}
            18:01:30 gave up, month stays open
            18:01:30 job import-bank-lines ended at 17:59:40 with exit 1 (seen in the shared table)"""},
          "The answer names the dead import that holds the month and the command that frees it."),
         ("deny", "Closing step · cooperative bakery, July", ends("service_answer"), {"log": """
            18:00:00 close month 2026-07, 14 accounts
            18:00:30 POST ledger/close -> 409 {"error":"cannot close"}
            18:01:30 POST ledger/close -> 409 {"error":"cannot close"}
            18:01:30 gave up, month stays open
            18:01:30 job import-bank-lines ended at 17:59:40 with exit 0 (seen in the shared table)"""},
          "The ledger refuses with no reason, and the import ended well. Only the log of the ledger can say what blocks the month."))

    shared = {"step": "merge-guest-lists, exit code 1"}
    pair("WFL-2", "guest-lists", shared,
         ("both", "Merge step · village wedding, list of March", ends(), {"log": """
            left  guests-a.csv 210 rows, key email
            right guests-b.csv 198 rows, key email
            check: the key must be unique in each file
            guests-b.csv: 'd.moor@post.example' is on rows 17 and 164
            merge refused, exit 1"""},
          "The log names the file, the address and the two rows. One of them must go."),
         ("count", "Merge step · village wedding, list of April", ends("unshown_value"), {"log": """
            left  guests-a.csv 214 rows, key email
            right guests-b.csv 203 rows, key email
            check: the key must be unique in each file
            check failed for guests-b.csv: 202 different keys in 203 rows
            merge refused, exit 1"""},
          "One address is in the file two times, but the log does not say which one. The file must be read."))

    shared = {"step": "sensor-calibration, bench 2"}
    pair("WFL-2", "calibration", shared,
         ("stopped", "Calibration step · greenhouse sensors, bench 2", ends("outside_stop"), {"log": """
            bench 2: 24 sensors, 3 points each
            sensor 1..9 ok
            sensor 10: point 2 of 3
            received SIGINT, saving state
            state saved, sensor 10 is not complete
            exit 130"""},
          "Something outside asked for the stop and gave no reason. The history of the scheduler is the next source."),
         ("range", "Calibration step · greenhouse sensors, second round", ends("unshown_value"), {"log": """
            bench 2: 24 sensors, 3 points each
            sensor 1..9 ok
            sensor 10: 3 readings taken, fitting the curve
            fit failed: a reading is outside of the table
            state saved, sensor 10 is not complete
            exit 1"""},
          "The fit failed on one of the three readings of sensor 10, and the log does not show which one or its value. The saved readings are the next source."))

    shared = {"step": "build-search-cache, container cache-build"}
    pair("WFL-2", "search-cache", shared,
         ("panic", "Cache step · library catalogue, branch east", ends(), {"log": """
            12:00:00 loading 61 shelves
            12:00:04 shelf 40: 0 books
            panic: runtime error: index out of range [0] with length 0
            goroutine 1 [running]:
            main.firstTitle(...)
                    /src/cache.go:88
            main.build({0xc00011a000, 0x3d, 0x3d})
                    /src/cache.go:51 +0x1f4
            main.main()
                    /src/main.go:19 +0x85
            exit status 2"""},
          "An empty shelf reaches `firstTitle`, which reads the first book. The log shows the shelf and the line of code."),
         ("cut", "Cache step · library catalogue, branch west", ends("silence"), {"log": """
            12:00:00 loading 61 shelves
            12:00:04 shelf 40: 212 books
            12:00:09 shelf 61: 90 books
            12:00:09 sorting 18,402 titles
            12:00:11 writing cache, 10%
            12:00:12 writing cache, 20%"""},
          "The log stops at 20% of the write. Nothing in it explains the end, so the container events come next."))

    shared = {"step": "badge-sync, run of 09:00"}
    pair("WFL-2", "badge-sync", shared,
         ("directory", "Badge step · science fair, 09:00", ends("service_answer"), {"log": """
            09:00:00 sync 640 badges with directory.fair.example
            09:00:01 token accepted
            09:00:02 GET /people?page=1 200, 200 people
            09:00:03 GET /people?page=2 500 {"message":"unexpected condition"}
            09:00:33 GET /people?page=2 500 {"message":"unexpected condition"}
            09:00:33 page 2 not readable, 0 badges changed, exit 1"""},
          "Page 2 of the directory fails with a message that says nothing. The log of the directory service is next."),
         ("pending", "Badge step · science fair, second hall", ends("never_started"), {"log": """
            09:00:00 [runner] step badge-sync is waiting for a free slot
            09:10:00 [runner] step badge-sync is waiting for a free slot
            09:20:00 [runner] step badge-sync is waiting for a free slot
            09:30:00 [runner] step badge-sync marked as failed
            (no lines from the step)"""},
          "The step never wrote a line. The runner marked it as failed after a wait, and the scheduler knows what held the slots."))
