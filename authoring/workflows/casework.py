"""casework: seven office decisions that need a policy, a file of records and some steps of reading and arithmetic.

A seeded generator writes the file of a case. `facts` computes the hidden facts from the case, and the rule of the task turns them
into the answer. The two rows of a pair are the same case with one edit. Each task has four options and three levels, and each level
has one pair for each of the six pairs of options, so each option is the answer for 25% of the rows. The level sets how many records
must be read and combined: 1 has a handful, 3 has the records of other cases, old records and exceptions around the ones that count.
"""
from __future__ import annotations

import copy
import itertools
import random
from datetime import date, datetime, timedelta

from . import row, task

LEVELS = (1, 2, 3)
SERIES = ""  # another text gives other cases of the same kind and difficulty
PEOPLE = ["Ines", "Tamar", "Bo", "Renske", "Malik", "Oona", "Pavel", "Suri", "Tove", "Jaro", "Leto", "Runa"]


def table(style, header, records):
    """The same records as a text table, as CSV or as one line for each record."""
    cells = [[str(c) for c in r] for r in records]
    if style == "csv":
        return "\n".join(",".join(r) for r in [header, *cells])
    if style == "lines":
        return "\n".join("; ".join(f"{h}: {c}" for h, c in zip(header, r)) for r in cells)
    width = [max(len(r[i]) for r in [header, *cells]) for i in range(len(header))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r, width)).rstrip() for r in [header, *cells])


def yes(value):
    return "yes" if value else "no"


def changed(case, *path, value):
    """A copy of the case with one value changed."""
    other = copy.deepcopy(case)
    place = other
    for key in path[:-1]:
        place = place[key]
    place[path[-1]] = value
    return other


class Refund:
    ident, category, name, ask = "WFC-1", "commerce", "What does this return get?", "What does the customer get for this return?"
    shape, input_type = "classify", "order, workshop notes and messages"
    options = {"full_refund": "The customer gets the money back.", "replacement": "The customer gets the same item again.",
               "store_credit": "The customer gets a voucher for the price.", "no_refund": "The customer gets nothing."}
    goods = ["desk lamp", "rain jacket", "tea kettle", "bicycle pump", "camping stove", "wall clock", "hand mixer", "tripod", "door mat", "garden hose"]

    @staticmethod
    def rule(facts):
        if facts["confirmed_fault"] and facts["day"] <= 730:
            return "full_refund" if facts["day"] <= 30 else "replacement"
        if facts["final_sale"] or facts["used"] or facts["day"] > 60:
            return "no_refund"
        return "full_refund" if facts["day"] <= 14 else "store_credit"

    def case(self, rng, level):
        size = {1: 1, 2: 4, 3: 7}[level]
        ordered = date(2026, rng.randrange(1, 7), rng.randrange(1, 28))
        names = rng.sample(self.goods, size)
        if level == 3:
            names[-1] = names[0]
        parcels = [ordered + timedelta(rng.randrange(2, 9))]
        while len(parcels) < {1: 1, 2: 2, 3: 4}[level]:
            parcels.append(parcels[-1] + timedelta(rng.randrange(4, 25)))
        lines = [{"no": n + 1, "item": name, "price": rng.randrange(12, 190), "final": rng.random() < .25, "parcel": rng.randrange(len(parcels)),
                  "test": rng.choice(["none", "none", "fault", "customer", "used", "clean"])} for n, name in enumerate(names)]
        target = rng.randrange(size)
        first = parcels[lines[target]["parcel"]] + timedelta(rng.choice([rng.randrange(1, 15), rng.randrange(15, 31), rng.randrange(31, 61), rng.randrange(61, 120)]))
        return {"level": level, "style": rng.choice(["text", "csv", "lines"]), "ordered": ordered, "parcels": parcels, "lines": lines, "target": target, "asked": first,
                "customer": rng.choice(PEOPLE), "claim": rng.choice(["It is broken, so I want my money back.", "I never used it.", "I am sure that I am still in time.", "Your page says that returns are free."]),
                "later": rng.randrange(3, 20)}

    def edits(self, rng, case):
        place = case["target"]
        for test in ("none", "fault", "customer", "used", "clean"):
            yield changed(case, "lines", place, "test", value=test)
        yield changed(case, "lines", place, "final", value=not case["lines"][place]["final"])
        for days in (3, 9, 14, 15, 22, 30, 31, 45, 60, 61, 80):
            yield changed(case, "asked", value=case["parcels"][case["lines"][place]["parcel"]] + timedelta(days))

    def facts(self, case):
        line = case["lines"][case["target"]]
        return {"day": (case["asked"] - case["parcels"][line["parcel"]]).days, "confirmed_fault": line["test"] == "fault",
                "final_sale": line["final"], "used": line["test"] in ("used", "customer")}

    def state(self, case):
        line = case["lines"][case["target"]]
        notes = {"fault": "tested, fault confirmed, not caused by the customer", "customer": "tested, damage caused by the customer (a fall), no fault of the item",
                 "used": "signs of use, no fault found", "clean": "like new, no fault found", "none": "not sent in, not tested"}
        messages = [(case["asked"], f"I want to return line {line['no']}, the {line['item']}. {case['claim']}")]
        if case["level"] > 1:
            messages.append((case["asked"] + timedelta(case["later"]), f"I wrote to you before about the {line['item']}. What happens with my return?"))
        if case["level"] > 2:
            other = case["lines"][(case["target"] + 1) % len(case["lines"])]
            messages.append((case["parcels"][line["parcel"]] + timedelta(1), f"Line {other['no']}, the {other['item']}: can I get it in another colour?"))
        messages.sort()
        return {"question_about": f"the return of line {line['no']}, {line['item']}",
                "order": f"ordered {case['ordered']}\n" + table(case["style"], ["line", "item", "price", "final sale", "parcel"],
                                                               [(x["no"], x["item"], x["price"], yes(x["final"]), x["parcel"] + 1) for x in case["lines"]]),
                "parcels": "\n".join(f"parcel {n}: delivered {day}" for n, day in enumerate(case["parcels"], 1)),
                "workshop": "\n".join(f"line {x['no']}: {notes[x['test']]}" for x in case["lines"]),
                "messages": "\n".join(f"{day} {case['customer']}: {words}" for day, words in messages)}

    def why(self, case, facts):
        return (f"The customer asked on day {facts['day']} after the delivery of this line; confirmed fault: {yes(facts['confirmed_fault'])}, "
                f"final sale: {yes(facts['final_sale'])}, signs of use or damage by the customer: {yes(facts['used'])}.")


class Expenses:
    ident, category, name, ask = "WFC-2", "finance", "What happens with this expense claim?", "What happens with this expense claim?"
    shape, input_type = "route", "expense claim"
    options = {"pay": "Pay the full claim.", "pay_capped": "Pay, but cut the lines that are over a limit.",
               "ask_receipt": "Send it back, because a receipt is missing.", "send_to_manager": "Wait for the approval of the manager."}
    rates = {"CHF": 1.1, "PLN": 0.25, "GBP": 1.2, "DKK": 0.13}
    cities = {"Arnhem": 130, "Basel": 190, "Gdynia": 95, "Leeds": 150}

    @staticmethod
    def rule(facts):
        if facts["lines_over_25_without_receipt"]:
            return "ask_receipt"
        if facts["total"] > 600 and not facts["approved_by_manager"]:
            return "send_to_manager"
        return "pay_capped" if facts["days_over_meal_limit"] or facts["nights_over_limit"] else "pay"

    def case(self, rng, level):
        start = date(2026, rng.randrange(1, 12), rng.randrange(1, 24))
        people = rng.sample(PEOPLE, 4)
        foreign = rng.sample(sorted(self.rates), 2)
        money = {1: ["EUR"], 2: ["EUR", foreign[0]], 3: ["EUR", *foreign]}[level]
        lines, days = [], [start + timedelta(n) for n in range({1: 2, 2: 3, 3: 5}[level])]
        for n in range({1: 4, 2: 8, 3: 13}[level]):
            kind = rng.choice(["meal", "meal", "hotel", "train", "taxi", "course fee"]) if n > 1 else ["hotel", "meal"][n]
            free = [d for d in days if d not in [x["day"] for x in lines if x["kind"] == "hotel"]]
            kind = "train" if kind == "hotel" and not free else kind
            coin = rng.choice(money)
            euro = {"meal": rng.randrange(8, 32), "hotel": rng.randrange(80, 170), "train": rng.randrange(18, 95), "taxi": rng.randrange(9, 40), "course fee": rng.randrange(90, 390)}[kind]
            lines.append({"day": rng.choice(free if kind == "hotel" else days), "kind": kind, "city": rng.choice(sorted(self.cities)) if kind == "hotel" else "-",
                          "amount": round(euro / self.rates.get(coin, 1)), "coin": coin, "receipt": rng.random() < (.95 if euro > 25 else .4)})
        lines.sort(key=lambda x: (x["day"], x["kind"]))
        number = rng.randrange(300, 900)
        return {"level": level, "style": rng.choice(["text", "csv", "lines"]), "number": number, "claimant": people[0], "manager": people[1], "others": people[2:], "money": money,
                "lines": lines, "approver": rng.choice([None, people[1], people[2]]), "approved_claim": number,
                "remark": rng.choice(["this is all normal, just pay it", "I think a limit is broken somewhere", "the total looks high to me", "all receipts are there, I believe"])}

    def edits(self, rng, case):
        for n, line in enumerate(case["lines"]):
            yield changed(case, "lines", n, "receipt", value=not line["receipt"])
            for factor in (.6, 1.5, 1.9):
                yield changed(case, "lines", n, "amount", value=round(line["amount"] * factor))
            if line["kind"] == "hotel":
                for city in self.cities:
                    yield changed(case, "lines", n, "city", value=city)
        for person in (None, case["manager"], case["others"][0]):
            yield changed(case, "approver", value=person)
        yield changed(case, "approved_claim", value=case["number"] - 14)

    def facts(self, case):
        euro = [x["amount"] * self.rates.get(x["coin"], 1) for x in case["lines"]]
        meals = {}
        for line, value in zip(case["lines"], euro):
            if line["kind"] == "meal":
                meals[line["day"]] = meals.get(line["day"], 0) + value
        nights = [value - self.cities[line["city"]] for line, value in zip(case["lines"], euro) if line["kind"] == "hotel"]
        close = [abs(sum(euro) - 600) < 4, *(abs(v - 25) < .6 for v in euro), *(abs(v - 45) < .6 for v in meals.values()), *(abs(v) < .6 for v in nights)]
        if any(close):
            return None
        return {"lines_over_25_without_receipt": sum(v > 25 and not line["receipt"] for line, v in zip(case["lines"], euro)), "total": round(sum(euro), 2),
                "approved_by_manager": case["approver"] == case["manager"] and case["approved_claim"] == case["number"],
                "days_over_meal_limit": sum(v > 45 for v in meals.values()), "nights_over_limit": sum(v > 0 for v in nights)}

    def state(self, case):
        approval = f"claim {case['approved_claim']} approved by {case['approver']}" if case["approver"] else "none"
        out = {"claim": f"number {case['number']}, claimant {case['claimant']}, manager of {case['claimant']}: {case['manager']}",
               "lines": table(case["style"], ["date", "kind", "city", "amount", "currency", "receipt"],
                              [(x["day"], x["kind"], x["city"], x["amount"], x["coin"], yes(x["receipt"])) for x in case["lines"]]),
               "hotel_limits_eur": ", ".join(f"{c} {v}" for c, v in self.cities.items()), "approvals": approval,
               "comment": f"{case['others'][1]}: {case['remark']}"}
        if len(case["money"]) > 1:
            out["rates"] = ", ".join(f"1 {c} = {self.rates[c]} EUR" for c in case["money"][1:])
        return out

    def why(self, case, facts):
        return (f"In EUR the total is {facts['total']}, approved by the manager: {yes(facts['approved_by_manager'])}. Lines over 25 without a receipt: "
                f"{facts['lines_over_25_without_receipt']}, days over the meal limit: {facts['days_over_meal_limit']}, hotel lines over the limit: {facts['nights_over_limit']}.")


class Access:
    ident, category, name, ask = "WFC-3", "engineering", "What does this access request get?", "What is the result of this access request?"
    shape, input_type = "route", "access request and role records"
    options = {"grant": "Give the role with no end date.", "grant_temporary": "Give the role for 90 days.",
               "needs_owner": "Wait for the approval of the system owner.", "deny": "Refuse the request."}
    systems = ["ledger", "payroll", "warehouse", "clinic-notes", "tickets", "maps"]
    verbs = ["reader", "editor", "approver", "exporter", "admin"]

    @staticmethod
    def rule(facts):
        if facts["conflicting_role_held"] or (facts["restricted"] and not facts["training_valid"]):
            return "deny"
        if (facts["restricted"] or facts["admin"]) and not facts["owner_approved"]:
            return "needs_owner"
        return "grant_temporary" if facts["contractor"] or facts["admin"] else "grant"

    def case(self, rng, level):
        day = date(2026, rng.randrange(3, 12), rng.randrange(1, 28))
        systems = rng.sample(self.systems, {1: 2, 2: 3, 3: 4}[level])
        people = rng.sample(PEOPLE, 6)
        roles = [f"{s}-{v}" for s in systems for v in self.verbs]
        roles = sorted(rng.sample(roles, {1: 4, 2: 7, 3: 12}[level]))
        catalogue = {r: {"class": rng.choice(["open", "internal", "restricted"]), "conflict": "-"} for r in roles}
        target = rng.choice(roles)
        others = [r for r in roles if r != target]
        enemy = rng.choice(others)
        first, second = rng.sample([target, enemy], 2)
        catalogue[first]["conflict"] = second
        if level > 1:
            a, b = rng.sample([r for r in others if r != enemy], 2)
            catalogue[a]["conflict"] = b
        held = []
        for r in rng.sample(others, {1: 1, 2: 3, 3: 5}[level]):
            begin = day - timedelta(rng.randrange(60, 900))
            held.append({"role": r, "from": begin, "to": rng.choice([None, day - timedelta(rng.randrange(5, 50)), day + timedelta(rng.randrange(20, 200))])})
        system = target.rsplit("-", 1)[0]
        return {"level": level, "style": rng.choice(["text", "csv", "lines"]), "day": day, "person": people[0], "contractor": rng.random() < .4, "target": target, "enemy": enemy,
                "owners": dict(zip(systems, people[1:])), "system": system, "catalogue": catalogue, "held": held,
                "training": day - timedelta(rng.choice([rng.randrange(20, 350), rng.randrange(372, 600)])), "first_training": day - timedelta(rng.randrange(700, 1100)),
                "approver": rng.choice([None, people[1 + systems.index(system)], people[5]]), "approved_role": target,
                "remark": rng.choice(["we need this today", "I had the same role in my old team", "please give it with no end date", "my team lead knows about it"])}

    def edits(self, rng, case):
        yield changed(case, "contractor", value=not case["contractor"])
        for days in (30, 200, 340, 380, 500):
            yield changed(case, "training", value=case["day"] - timedelta(days))
        for person in (None, case["owners"][case["system"]], next(p for s, p in case["owners"].items() if s != case["system"])):
            yield changed(case, "approver", value=person)
        for kind in ("open", "internal", "restricted"):
            yield changed(case, "catalogue", case["target"], "class", value=kind)
        for n, held in enumerate(case["held"]):
            for end in (None, case["day"] - timedelta(9)):
                yield changed(case, "held", n, "to", value=end)
            if case["enemy"] not in [h["role"] for h in case["held"]]:
                yield changed(case, "held", n, "role", value=case["enemy"])

    def facts(self, case):
        now = {h["role"] for h in case["held"] if h["to"] is None or h["to"] >= case["day"]}
        book, target = case["catalogue"], case["target"]
        return {"conflicting_role_held": any(book[r]["conflict"] == target or book[target]["conflict"] == r for r in now), "restricted": book[target]["class"] == "restricted",
                "training_valid": (case["day"] - case["training"]).days <= 365, "admin": target.endswith("-admin"), "contractor": case["contractor"],
                "owner_approved": case["approver"] == case["owners"][case["system"]] and case["approved_role"] == target}

    def state(self, case):
        training = [case["first_training"]] * (case["level"] > 1) + [case["training"]]
        return {"request": f"{case['day']}: {case['person']} ({'contractor' if case['contractor'] else 'employee'}) asks for the role {case['target']}. \"{case['remark']}\"",
                "approvals": f"{case['approver']}: approved, {case['approved_role']} for {case['person']}" if case["approver"] else "none",
                "system_owners": ", ".join(f"{s}: {p}" for s, p in case["owners"].items()),
                "role_catalogue": table(case["style"], ["role", "data", "conflicts with"], [(r, v["class"], v["conflict"]) for r, v in case["catalogue"].items()]),
                f"roles_of_{case['person'].lower()}": table(case["style"], ["role", "from", "to"], [(h["role"], h["from"], h["to"] or "no end") for h in case["held"]]),
                "privacy_training": ", ".join(f"passed {d}" for d in training)}

    def why(self, case, facts):
        return (f"Conflicting role held now: {yes(facts['conflicting_role_held'])}; restricted data: {yes(facts['restricted'])}; training valid: {yes(facts['training_valid'])}; "
                f"approved by the owner of {case['system']}: {yes(facts['owner_approved'])}; admin role: {yes(facts['admin'])}; contractor: {yes(facts['contractor'])}.")


class Clock:
    ident, category, name, ask = "WFC-4", "support", "Is the first answer in time?", "Is the first answer to this ticket in time?"
    shape, input_type = "classify", "ticket log"
    options = {"met": "A person answered within the target.", "missed": "The target passed before a person answered.",
               "running": "No person has answered yet, and there is time left.", "no_target": "The contract gives no target for this ticket."}
    plans = {"Basic": {"high": 8, "normal": None, "low": None}, "Plus": {"high": 4, "normal": 16, "low": None}, "Premium": {"high": 2, "normal": 8, "low": 24}}

    @staticmethod
    def rule(facts):
        if facts["target_hours"] is None:
            return "no_target"
        if facts["minutes_used"] > 60 * facts["target_hours"]:
            return "missed"
        return "met" if facts["answered"] else "running"

    @staticmethod
    def minutes(case, start, end):
        """Support minutes between two times: Monday to Friday, 09:00 to 17:00, without holidays."""
        total, day = 0, start.date()
        while day <= end.date():
            if day.weekday() < 5 and day not in case["holidays"]:
                opens, closes = datetime(day.year, day.month, day.day, 9), datetime(day.year, day.month, day.day, 17)
                total += max(0, int((min(end, closes) - max(start, opens)).total_seconds() // 60))
            day += timedelta(1)
        return total

    def case(self, rng, level):
        monday = date(2026, 1, 5) + timedelta(7 * rng.randrange(48))
        day = monday + timedelta(rng.choice([0, 1, 2, 3, 4] if level == 1 else [2, 3, 4]))
        come = datetime(day.year, day.month, day.day, rng.randrange(9, 17), rng.randrange(0, 60, 5))
        holidays = [monday + timedelta(rng.choice([4, 7]))] if level == 3 else []
        events, at = [], come
        plan, severity = rng.choice(sorted(self.plans)), rng.choice(["high", "normal", "low"])

        def later(low, high):
            nonlocal at
            at += timedelta(minutes=rng.randrange(low, high, 5))
            while at.weekday() > 4 or not 9 <= at.hour < 17:
                at += timedelta(minutes=35)
            return at
        events.append({"at": come + timedelta(minutes=1), "kind": "auto"})
        for _ in range(level - 1):
            events.append({"at": later(20, 200), "kind": "wait"})
            events.append({"at": later(90, 1500), "kind": "open"})
            if rng.random() < .6:
                events.append({"at": later(5, 60), "kind": "note", "who": rng.choice(PEOPLE)})
        events.append({"at": later(30, 900), "kind": rng.choice(["answer", "answer", "note"]), "who": rng.choice(PEOPLE)})
        return {"level": level, "plan": plan, "severity": severity, "come": come, "events": events, "now": later(30, 600), "holidays": holidays,
                "number": rng.randrange(4000, 9900), "remark": rng.choice(["We wait for days already!", "Thank you for the quick help.", "This is late again.", "No hurry from our side."])}

    def edits(self, rng, case):
        for plan in self.plans:
            yield changed(case, "plan", value=plan)
        for severity in ("high", "normal", "low"):
            yield changed(case, "severity", value=severity)
        last = len(case["events"]) - 1
        yield changed(case, "events", last, "kind", value="note" if case["events"][last]["kind"] == "answer" else "answer")
        for hours in (-3, -2, -1, 1, 2, 3, 24, 48):
            moved = case["events"][last]["at"] + timedelta(hours=hours)
            if case["events"][last - 1]["at"] < moved < case["now"] and moved.weekday() < 5 and 9 <= moved.hour < 17:
                yield changed(case, "events", last, "at", value=moved)
            moved = case["now"] + timedelta(hours=hours)
            if moved > case["events"][last]["at"] and moved.weekday() < 5 and 9 <= moved.hour < 17:
                yield changed(case, "now", value=moved)

    def facts(self, case):
        used, start, answered = 0, case["come"], False
        for event in case["events"]:
            if event["kind"] == "wait":
                used, start = used + self.minutes(case, start, event["at"]), None
            elif event["kind"] == "open":
                start = event["at"]
            elif event["kind"] == "answer":
                used, answered = used + self.minutes(case, start, event["at"]), True
                break
        if not answered:
            used += self.minutes(case, start, case["now"])
        hours = self.plans[case["plan"]][case["severity"]]
        if hours and abs(used - 60 * hours) < 15:
            return None
        return {"target_hours": hours, "minutes_used": used, "answered": answered}

    def state(self, case):
        def stamp(at):
            return f"{at:%a %Y-%m-%d %H:%M}"
        words = {"auto": "automatic reply: we have your ticket", "wait": "automatic request for a log file, status: waiting for customer",
                 "open": "customer sent the file, status: open", "note": "internal note by {who}: I look into it", "answer": "answer to the customer by {who}"}
        log = [(case["come"], f"ticket received, severity {case['severity']}. Customer: \"{case['remark']}\"")]
        log += [(e["at"], words[e["kind"]].format(**e)) for e in case["events"]] + [(case["now"], "now")]
        targets = "\n".join(f"{plan}: " + ", ".join(f"{s} {str(h) + ' h' if h else 'no target'}" for s, h in row.items()) for plan, row in self.plans.items())
        out = {"ticket": f"{case['number']}, plan of the customer: {case['plan']}", "first_answer_targets": targets, "log": "\n".join(f"{stamp(at)}  {text}" for at, text in log)}
        if case["holidays"]:
            out["holidays"] = ", ".join(f"{d:%a %Y-%m-%d}" for d in case["holidays"])
        return out

    def why(self, case, facts):
        target = f"{facts['target_hours']} h" if facts["target_hours"] else "none"
        return f"Target: {target}. The clock used {facts['minutes_used'] // 60} h {facts['minutes_used'] % 60} min of support time; answered by a person: {yes(facts['answered'])}."


class Strikes:
    ident, category, name, ask = "WFC-5", "safety", "What happens with this account?", "What happens with this account?"
    shape, input_type = "classify", "moderation history"
    options = {"no_action": "Close the report.", "warn": "Send a warning.", "suspend": "Close the account for seven days.", "ban": "Close the account for good."}
    points = {"spam": 1, "off-topic adverts": 1, "insult": 2, "fake review": 2, "threat": 3}
    names = ["mira_k", "mirak", "mira.k", "tomato_fan", "tomatofan", "old_otter", "old-otter7"]

    @staticmethod
    def rule(facts):
        if not facts["report_confirmed"]:
            return "no_action"
        if facts["total_points"] >= 6:
            return "ban"
        return "suspend" if facts["total_points"] >= 3 else "warn"

    def case(self, rng, level):
        today = date(2026, rng.randrange(5, 13), rng.randrange(1, 28))
        account = rng.choice(self.names)
        near = [n for n in self.names if n[0] == account[0] and n != account]
        strikes = []
        for _ in range({1: 2, 2: 5, 3: 10}[level]):
            strikes.append({"day": today - timedelta(rng.choice([rng.randrange(3, 89), rng.randrange(92, 200)])), "account": rng.choice(near) if level == 3 and rng.random() < .4 else account,
                            "kind": rng.choice(sorted(self.points)), "appeal": rng.choice(["-", "-", "-", "refused", "accepted", "open"]) if level > 1 else "-"})
        strikes.sort(key=lambda s: s["day"])
        return {"level": level, "style": rng.choice(["text", "csv", "lines"]), "today": today, "account": account, "strikes": strikes, "kind": rng.choice(sorted(self.points)),
                "confirmed": rng.random() < .8, "reporter": rng.choice(PEOPLE), "moderator": rng.choice(PEOPLE),
                "remark": rng.choice(["ban this person now", "it was only a joke, I think", "this is the tenth time", "maybe a warning is enough"])}

    def edits(self, rng, case):
        yield changed(case, "confirmed", value=not case["confirmed"])
        for days in (-60, -30, 30, 60, 85):
            if case["today"] + timedelta(days) > case["strikes"][-1]["day"]:
                yield changed(case, "today", value=case["today"] + timedelta(days))
        for kind in self.points:
            yield changed(case, "kind", value=kind)
        for n, strike in enumerate(case["strikes"]):
            if case["level"] > 1:
                for appeal in ("-", "accepted", "open"):
                    yield changed(case, "strikes", n, "appeal", value=appeal)
            for kind in self.points:
                yield changed(case, "strikes", n, "kind", value=kind)

    def facts(self, case):
        valid = [s for s in case["strikes"] if s["account"] == case["account"] and (case["today"] - s["day"]).days <= 90 and s["appeal"] != "accepted"]
        old = sum(self.points[s["kind"]] for s in valid)
        return {"report_confirmed": case["confirmed"], "points_before": old, "points_of_this_report": self.points[case["kind"]], "total_points": old + self.points[case["kind"]]}

    def state(self, case):
        verdict = "confirmed" if case["confirmed"] else "not confirmed, the post is allowed"
        return {"new_report": f"{case['today']}, account {case['account']}, reported as {case['kind']} by {case['reporter']}: \"{case['remark']}\"\nmoderator {case['moderator']}: {verdict}",
                "points": ", ".join(f"{k} {v}" for k, v in self.points.items()),
                "earlier_strikes": table(case["style"], ["date", "account", "kind", "appeal"], [(s["day"], s["account"], s["kind"], s["appeal"]) for s in case["strikes"]])}

    def why(self, case, facts):
        return (f"Report confirmed: {yes(facts['report_confirmed'])}. Valid earlier strikes of {case['account']} give {facts['points_before']} points, "
                f"and this report gives {facts['points_of_this_report']}, together {facts['total_points']}.")


class Stock:
    ident, category, name, ask = "WFC-6", "commerce", "What to do about this stock?", "What must the planner do for this item?"
    shape, input_type = "route", "stock records"
    options = {"wait": "Do nothing now, the stock is enough.", "order": "Order from the supplier.", "move_stock": "Move stock from another site.", "stop": "Order no more, because the item ends."}
    sites = ["Fenholt", "Marrow Quay", "Upper Lind", "Saltby"]
    goods = ["cork board", "oak shelf", "wool rug", "glass jar", "paper lantern", "linen towel"]

    @staticmethod
    def rule(facts):
        if facts["item_ends"]:
            return "stop"
        if facts["shortage"] <= 0:
            return "wait"
        return "move_stock" if facts["best_surplus_on_open_route"] >= facts["shortage"] else "order"

    def case(self, rng, level):
        today = date(2026, rng.randrange(1, 12), rng.randrange(1, 27))
        sites = rng.sample(self.sites, {1: 2, 2: 3, 3: 4}[level])
        items = rng.sample(self.goods, {1: 1, 2: 2, 3: 3}[level])
        stock = {}
        for item in items:
            for site in sites:
                sales = rng.randrange(2, 12)
                stock[f"{item}|{site}"] = {"hand": rng.randrange(20, 160), "reserved": rng.randrange(0, 30), "blocked": rng.choice([0, 0, rng.randrange(2, 20)]), "sales": sales, "safety": rng.randrange(5, 30)}
        lead = {item: rng.randrange(4, 15) for item in items}
        incoming = [{"item": rng.choice(items), "site": rng.choice(sites), "pieces": rng.randrange(10, 70), "day": today + timedelta(rng.randrange(1, 28))} for _ in range({1: 1, 2: 3, 3: 6}[level])]
        return {"level": level, "style": rng.choice(["text", "csv", "lines"]), "today": today, "sites": sites, "items": items, "stock": stock, "lead": lead, "incoming": incoming,
                "ends": {item: rng.random() < .25 for item in items}, "routes": {site: rng.random() < .7 for site in sites[1:]},
                "remark": rng.choice(["the shelf looks full to me", "I would order at once", "the other sites always have too much", "nobody buys this any more"]), "who": rng.choice(PEOPLE)}

    def edits(self, rng, case):
        item, site = case["items"][0], case["sites"][0]
        yield changed(case, "ends", item, value=not case["ends"][item])
        for other in case["routes"]:
            yield changed(case, "routes", other, value=not case["routes"][other])
            for hand in (15, 60, 110, 170, 220):
                yield changed(case, "stock", f"{item}|{other}", "hand", value=hand)
        for hand in (15, 40, 75, 110, 150, 190):
            yield changed(case, "stock", f"{item}|{site}", "hand", value=hand)
        for n, load in enumerate(case["incoming"]):
            for days in (2, 25):
                yield changed(case, "incoming", n, "day", value=case["today"] + timedelta(days))

    def shortage(self, case, item, site):
        """How many pieces are missing at the site at the end of the lead time. Below zero is a surplus."""
        here, end = case["stock"][f"{item}|{site}"], case["today"] + timedelta(case["lead"][item])
        coming = sum(x["pieces"] for x in case["incoming"] if (x["item"], x["site"]) == (item, site) and x["day"] <= end)
        return here["sales"] * case["lead"][item] + here["safety"] - (here["hand"] - here["reserved"] - here["blocked"] + coming)

    def facts(self, case):
        item, site = case["items"][0], case["sites"][0]
        if any(x["hand"] < x["reserved"] + x["blocked"] for x in case["stock"].values()):
            return None
        surplus = [-self.shortage(case, item, other) for other, is_open in case["routes"].items() if is_open]
        return {"item_ends": case["ends"][item], "shortage": self.shortage(case, item, site), "best_surplus_on_open_route": max([0, *surplus])}

    def state(self, case):
        item, site = case["items"][0], case["sites"][0]
        order = sorted(case["stock"])
        return {"question_about": f"{item} at {site}, today is {case['today']}",
                "stock": table(case["style"], ["item", "site", "on hand", "reserved", "blocked", "sales per day", "safety stock"],
                               [(*key.split("|"), *(case["stock"][key][k] for k in ("hand", "reserved", "blocked", "sales", "safety"))) for key in order]),
                "items": "\n".join(f"{i}: lead time {case['lead'][i]} days, {'ends, a new model replaces it' if case['ends'][i] else 'stays in the catalogue'}" for i in sorted(case["items"])),
                "incoming": "\n".join(f"{x['day']}: {x['pieces']} x {x['item']} to {x['site']}" for x in case["incoming"]),
                "routes": "\n".join(f"{other} to {site}: {'open' if is_open else 'closed this month'}" for other, is_open in case["routes"].items()),
                "comment": f"{case['who']}: {case['remark']}"}

    def why(self, case, facts):
        lack = f"{facts['shortage']} pieces are missing" if facts["shortage"] > 0 else f"{-facts['shortage']} pieces are left over"
        return (f"The item ends: {yes(facts['item_ends'])}. At the end of the lead time {lack} at {case['sites'][0]}; "
                f"the largest surplus of one site with an open route is {facts['best_surplus_on_open_route']}.")


class Notice:
    ident, category, name, ask = "WFC-7", "legal", "Does this notice end the contract?", "Does this notice end the contract?"
    shape, input_type = "verify", "contract file"
    options = {"ends": "The contract ends at the end of the present term.", "renews": "The notice is too late, and the contract renews.",
               "not_valid": "The form or the signature is not accepted.", "cannot_tell": "The file does not show when the notice arrived."}
    abstain = "cannot_tell"
    forms = ["registered letter", "e-mail", "form on the customer page"]

    @staticmethod
    def rule(facts):
        if not facts["form_accepted"] or not facts["signer_has_the_right"]:
            return "not_valid"
        if facts["days_before_the_last_day"] is None:
            return "cannot_tell"
        return "ends" if facts["days_before_the_last_day"] >= 0 else "renews"

    @staticmethod
    def months_before(day, months):
        month = day.month - months
        return date(day.year + (month - 1) // 12, (month - 1) % 12 + 1, day.day)

    def case(self, rng, level):
        end = date(2026, rng.randrange(6, 13), rng.randrange(5, 28))
        changes, months = [], rng.choice([2, 3, 6])
        for n in range({1: 0, 2: 1, 3: 3}[level]):
            what = "months" if n == 0 else rng.choice(["months", "forms"])
            changes.append({"day": date(2024, 2, 1) + timedelta(150 * n + rng.randrange(100)), "what": what, "signed": rng.random() < .6,
                            "months": rng.choice([m for m in (1, 2, 3, 4, 6) if m != months]), "forms": sorted(rng.sample(self.forms, rng.choice([1, 2])))})
        people = rng.sample(PEOPLE, 4)
        case = {"level": level, "end": end, "months": months, "forms": sorted(rng.sample(self.forms, rng.choice([1, 2]))), "changes": changes, "form": rng.choice(self.forms),
                "signers": people[:2], "signer": rng.choice([people[0], people[1], people[2]]), "clerk": people[3], "shown": rng.random() < .8, "arrived": end, "transit": rng.randrange(1, 9),
                "thing": rng.choice(["cleaning of the reading room", "rent of two coffee machines", "storage of stage sets", "care of the aquarium"]),
                "remark": rng.choice(["for me this contract is over", "they are too late, I think", "the notice looks fine to me", "this will renew anyway"])}
        case["arrived"] = self.last_day(case) + timedelta(rng.randrange(-25, 26))
        return case

    def clause(self, case):
        """(notice months, accepted forms) after all changes that both parties signed."""
        months, forms = case["months"], case["forms"]
        for change in case["changes"]:
            if change["signed"]:
                months, forms = (change["months"], forms) if change["what"] == "months" else (months, change["forms"])
        return months, forms

    def last_day(self, case):
        return self.months_before(case["end"], self.clause(case)[0])

    def edits(self, rng, case):
        yield changed(case, "shown", value=not case["shown"])
        for form in self.forms:
            yield changed(case, "form", value=form)
        for person in (*case["signers"], case["signer"]):
            yield changed(case, "signer", value=person)
        for days in (-12, -3, 0, 1, 4, 15):
            yield changed(case, "arrived", value=self.last_day(case) + timedelta(days))
        for n, change in enumerate(case["changes"]):
            yield changed(case, "changes", n, "signed", value=not change["signed"])

    def facts(self, case):
        if not case["shown"] and case["arrived"] - timedelta(case["transit"]) > self.last_day(case):
            return None
        return {"form_accepted": case["form"] in self.clause(case)[1], "signer_has_the_right": case["signer"] in case["signers"],
                "days_before_the_last_day": (self.last_day(case) - case["arrived"]).days if case["shown"] else None}

    def state(self, case):
        first = f"The contract runs until {case['end']} and renews for 12 months. Notice period: {case['months']} months. Accepted forms: {', '.join(case['forms'])}."
        changes = []
        for n, change in enumerate(case["changes"], 1):
            text = f"Notice period: {change['months']} months." if change["what"] == "months" else f"Accepted forms: {', '.join(change['forms'])}."
            changes.append(f"change {n}, {change['day']}: {text} {'Signed by both parties.' if change['signed'] else 'Draft, signed by the supplier only.'}")
        arrived = f"arrived {case['arrived']}" if case["shown"] else "arrival date not noted"
        out = {"contract": f"{case['thing']}. {first}", "may_sign_alone_for_the_customer": ", ".join(case["signers"]),
               "notice": f"dated {case['arrived'] - timedelta(case['transit'])}, sent as {case['form']}, signed by {case['signer']} for the customer, {arrived}",
               "comment": f"{case['clerk']}: {case['remark']}"}
        if changes:
            out["changes"] = "\n".join(changes)
        return out

    def why(self, case, facts):
        when = "is not in the file" if facts["days_before_the_last_day"] is None else f"was {case['arrived']}"
        return (f"Form accepted by the clause in force: {yes(facts['form_accepted'])}; signer may sign: {yes(facts['signer_has_the_right'])}. "
                f"The last day for the notice was {self.last_day(case)}, and the arrival {when}.")


FAMILIES = [Refund(), Expenses(), Access(), Clock(), Strikes(), Stock(), Notice()]


def find(family, level, first, second, number):
    """The first seed whose case gives `first`, with an edit that gives `second`. One edit is taken at random among those that work."""
    for seed in range(20_000):
        rng = random.Random(f"{SERIES}{family.ident}:{level}:{number}:{seed}")
        case = family.case(rng, level)
        facts = family.facts(case)
        if not facts or family.rule(facts) != first:
            continue
        works = [e for e in family.edits(rng, case) if family.state(e) != family.state(case) and (f := family.facts(e)) and family.rule(f) == second]
        if works:
            return case, rng.choice(works)
    raise ValueError(f"{family.ident} level {level}: no edit turns {first} into {second}")


def define():
    for family in FAMILIES:
        task(family.ident, category=family.category, name=family.name, ask=family.ask, options=family.options, shape=family.shape,
             input_type=family.input_type, expertise="none", rule=family.rule, abstain=getattr(family, "abstain", None))
        for level in LEVELS:
            for number, (first, second) in enumerate(itertools.combinations(family.options, 2), 1):
                if (level + number) % 2:
                    first, second = second, first
                for letter, case in zip("ab", find(family, level, first, second, number)):
                    facts = family.facts(case)
                    row(family.ident, f"level-{level}-{number}{letter}", pair=f"level-{level}-{number}", title=f"{family.input_type.capitalize()} · level {level} · case {number}{letter}",
                        facts=facts, state=family.state(case), why=family.why(case, facts), tags=[f"level:{level}"])
