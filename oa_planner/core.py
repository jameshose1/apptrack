"""Deterministic assessment planner (spec: starwish/planner_spec.md).

plan(req) takes one JSON-shaped dict and returns a JSON-shaped plan. Standard
library only. No I/O, no network, no clock reads: the current time comes in as
req["now"], so the same input always gives the same output.

A "day" is one awake span, labelled by its wake date: from wake + buffer to
bedtime - buffer (bedtime at or before the wake time means it falls after
midnight). The daily cap and the OA-per-day limit count per awake span.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

VERSION = "1"
UTC = timezone.utc
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
TYPE_ORDER = {"oa": 0, "exam": 1, "project": 2}
DEFAULT_OPTIONS = {
    "buffer_minutes": 15,
    "deadline_buffer_minutes": 60,
    "slot_minutes": 30,
    "min_block_minutes": 30,
    "max_block_minutes": 120,
    "max_oas_per_day": 1,
    "protect_days_before_exam": 1,
    "summary": False,
}
RULE_FOR = {"oa_limit": 6, "protected": 3, "cap": 4, "no_gap": 9, "past": 5}


class ValidationError(ValueError):
    """Bad input. .errors is a list of human-readable strings."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


# ---------- small helpers ----------

def _hm(s: str) -> time:
    h, m = s.split(":")
    t = time(int(h), int(m))
    return t


def _parse_dt(s: str, tz: ZoneInfo) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(UTC)


def _local(d: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(d, t, tzinfo=tz).astimezone(UTC)


def _iso(dt: datetime, tz: ZoneInfo) -> str:
    return dt.astimezone(tz).isoformat()


def _ceil_grid(dt: datetime, slot: int, tz: ZoneInfo) -> datetime:
    """Round up to the slot grid, aligned to local midnight."""
    loc = dt.astimezone(tz)
    midnight = datetime.combine(loc.date(), time(0), tzinfo=tz).astimezone(UTC)
    mins = (dt - midnight).total_seconds() / 60
    steps = -(-mins // slot)  # ceil
    return midnight + timedelta(minutes=steps * slot)


def _mins(a: datetime, b: datetime) -> int:
    return int((b - a).total_seconds() // 60)


def _subtract(start: datetime, end: datetime, busy: list) -> list:
    """Free gaps inside [start, end) after removing busy (s, e) intervals."""
    gaps, cur = [], start
    for s, e in sorted(busy):
        if e <= cur or s >= end:
            continue
        if s > cur:
            gaps.append((cur, s))
        cur = max(cur, e)
        if cur >= end:
            break
    if cur < end:
        gaps.append((cur, end))
    return gaps


def _fmt_day(dt: datetime, tz: ZoneInfo) -> str:
    loc = dt.astimezone(tz)
    return f"{WEEKDAYS[loc.weekday()]} {loc:%m-%d}"


def _fmt_dt(dt: datetime, tz: ZoneInfo) -> str:
    loc = dt.astimezone(tz)
    return f"{WEEKDAYS[loc.weekday()]} {loc:%m-%d %H:%M}"


# ---------- validation / normalisation ----------

def validate(req: dict) -> list[str]:
    """Return a list of problems with req (empty when it is usable)."""
    try:
        _normalise(req)
    except ValidationError as e:
        return e.errors
    return []


def _normalise(req: dict) -> dict:
    errs: list[str] = []
    if not isinstance(req, dict):
        raise ValidationError(["request must be a JSON object"])
    for k in ("timezone", "now", "sleep", "max_study_hours_per_day", "assessments"):
        if k not in req:
            errs.append(f"missing required field: {k}")
    if errs:
        raise ValidationError(errs)

    try:
        tz = ZoneInfo(str(req["timezone"]))
    except (ZoneInfoNotFoundError, ValueError):
        raise ValidationError([f"unknown timezone: {req['timezone']!r}"])

    def dt(s, where):
        try:
            return _parse_dt(str(s), tz)
        except ValueError:
            errs.append(f"{where}: not an ISO datetime: {s!r}")
            return None

    def hm(s, where):
        try:
            return _hm(str(s))
        except ValueError:
            errs.append(f"{where}: not an HH:MM time: {s!r}")
            return None

    now = dt(req["now"], "now")
    sleep = req.get("sleep") or {}
    bed = hm(sleep.get("bedtime", ""), "sleep.bedtime")
    wake = hm(sleep.get("wake", ""), "sleep.wake")
    if bed is not None and wake is not None and bed == wake:
        errs.append("sleep.bedtime and sleep.wake are the same time")

    try:
        cap_h = float(req["max_study_hours_per_day"])
        if not 0.5 <= cap_h <= 16:
            errs.append("max_study_hours_per_day must be between 0.5 and 16")
    except (TypeError, ValueError):
        errs.append("max_study_hours_per_day must be a number")
        cap_h = 0

    opts = dict(DEFAULT_OPTIONS)
    for k, v in (req.get("options") or {}).items():
        if k not in DEFAULT_OPTIONS:
            errs.append(f"options.{k}: unknown option")
            continue
        if k == "summary":
            opts[k] = bool(v)
        elif not isinstance(v, int) or isinstance(v, bool) or v < 0:
            errs.append(f"options.{k} must be a non-negative integer")
        else:
            opts[k] = v
    if opts["slot_minutes"] <= 0:
        errs.append("options.slot_minutes must be positive")
    if opts["min_block_minutes"] > opts["max_block_minutes"]:
        errs.append("options.min_block_minutes is larger than max_block_minutes")
    if opts["max_block_minutes"] <= 0:
        errs.append("options.max_block_minutes must be positive")

    classes = []
    for i, c in enumerate(req.get("classes") or []):
        days = c.get("days") or []
        bad = [d for d in days if d not in WEEKDAYS]
        if bad or not days:
            errs.append(f"classes[{i}].days must be a list of {WEEKDAYS}")
        s, e = hm(c.get("start", ""), f"classes[{i}].start"), hm(c.get("end", ""), f"classes[{i}].end")
        if s and e and e <= s:
            errs.append(f"classes[{i}]: end comes before start")
        classes.append({"label": str(c.get("label", "Class")),
                        "days": {WEEKDAYS.index(d) for d in days if d in WEEKDAYS},
                        "start": s, "end": e})

    busy = []
    for i, b in enumerate(req.get("busy") or []):
        s, e = dt(b.get("start", ""), f"busy[{i}].start"), dt(b.get("end", ""), f"busy[{i}].end")
        if s and e and e <= s:
            errs.append(f"busy[{i}]: end comes before start")
        busy.append({"label": str(b.get("label", "Busy")), "start": s, "end": e})

    exams, ids = [], set()
    for i, x in enumerate(req.get("exams") or []):
        xid = str(x.get("id", f"exam{i + 1}"))
        if xid in ids:
            errs.append(f"duplicate id: {xid}")
        ids.add(xid)
        s = dt(x.get("start", ""), f"exams[{i}].start")
        try:
            m = int(x.get("minutes", 0))
        except (TypeError, ValueError):
            m = 0
        if m <= 0:
            errs.append(f"exams[{i}].minutes must be a positive integer")
        exams.append({"id": xid, "course": str(x.get("course", "")),
                      "title": str(x.get("title") or f"{x.get('course', '')} exam"),
                      "start": s, "end": s + timedelta(minutes=m) if s else None})

    raw = req.get("assessments")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 50:
        errs.append("assessments must be a list of 1 to 50 items")
        raw = raw if isinstance(raw, list) else []
    items = []
    for i, a in enumerate(raw):
        aid = str(a.get("id", f"a{i + 1}"))
        if aid in ids:
            errs.append(f"duplicate id: {aid}")
        ids.add(aid)
        typ = a.get("type", "oa")
        if typ not in TYPE_ORDER:
            errs.append(f"assessments[{i}].type must be oa, exam or project")
            continue
        try:
            hours = float(a.get("estimated_hours", 0))
        except (TypeError, ValueError):
            hours = 0
        if not 0 < hours <= 100:
            errs.append(f"assessments[{i}].estimated_hours must be above 0 and at most 100")
        course = a.get("course")
        exam = None
        if typ == "exam":
            matches = [x for x in exams if x["course"] == course and x["start"]]
            if not course or not matches:
                errs.append(f"assessments[{i}]: type exam needs a course that matches an exams[].course")
            else:
                upcoming = [x for x in matches if now is None or x["start"] > now]
                exam = min(upcoming or matches, key=lambda x: x["start"])
        deadline = dt(a["deadline"], f"assessments[{i}].deadline") if a.get("deadline") else None
        if exam:
            deadline = min(deadline, exam["start"]) if deadline else exam["start"]
        if deadline is None:
            if not a.get("deadline"):
                errs.append(f"assessments[{i}].deadline is required")
        elif now is not None and not (now - timedelta(hours=12) <= deadline <= now + timedelta(days=365)):
            errs.append(f"assessments[{i}].deadline is more than 12h in the past or more than 365 days away")
        split = a.get("splittable")
        if split is None:
            split = typ != "oa"
        items.append({"id": aid, "title": str(a.get("title") or aid), "type": typ,
                      "course": course, "exam": exam, "deadline": deadline,
                      "minutes": int(round(hours * 60)), "splittable": bool(split)})

    if errs:
        raise ValidationError(errs)
    return {"tz": tz, "now": now, "bed": bed, "wake": wake, "cap": int(round(cap_h * 60)),
            "opts": opts, "classes": classes, "busy": busy, "exams": exams, "items": items}


# ---------- the planner ----------

def plan(req: dict) -> dict:
    """Build a study plan. Raises ValidationError on bad input."""
    n = _normalise(req)
    tz, now, o = n["tz"], n["now"], n["opts"]
    buf = timedelta(minutes=o["buffer_minutes"])
    slot = o["slot_minutes"]
    items = n["items"]
    for it in items:
        it["cutoff"] = it["deadline"] - timedelta(minutes=o["deadline_buffer_minutes"])

    # Awake spans, labelled by wake date, from the one containing now to the last cutoff.
    last = max([it["cutoff"] for it in items] + [now])
    bed_next = n["bed"] <= n["wake"]
    days, d = [], now.astimezone(tz).date() - timedelta(days=1)
    while True:
        wake = _local(d, n["wake"], tz)
        bed = _local(d + timedelta(days=1) if bed_next else d, n["bed"], tz)
        if wake > last:
            break
        if bed - buf > now and bed - buf > wake + buf:
            days.append({"date": d, "wake": wake, "bed": bed,
                         "start": max(wake + buf, now), "end": bed - buf,
                         "used": 0, "oas": [], "blocks": []})
        d += timedelta(days=1)

    # Fixed busy time: classes (expanded), one-off busy, exams. Padded by buffer.
    fixed = [(b["start"], b["end"]) for b in n["busy"]]
    fixed += [(x["start"], x["end"]) for x in n["exams"]]
    if days:
        d = days[0]["date"] - timedelta(days=1)
        while d <= days[-1]["date"] + timedelta(days=1):
            for c in n["classes"]:
                if d.weekday() in c["days"]:
                    fixed.append((_local(d, c["start"], tz), _local(d, c["end"], tz)))
            d += timedelta(days=1)
    fixed_padded = [(s - buf, e + buf) for s, e in fixed]

    # Exam protection windows: wake on the day N days before, until the exam starts.
    prot = []
    for x in n["exams"]:
        pd = x["start"].astimezone(tz).date() - timedelta(days=o["protect_days_before_exam"])
        prot.append({"exam": x, "start": _local(pd, n["wake"], tz), "end": x["start"]})

    def allowed(it, p):
        return it["type"] == "exam" and it["course"] == p["exam"]["course"]

    flags = []
    _overload_flags(n, days, fixed_padded, flags)

    placed: list[dict] = []
    order = sorted(items, key=lambda it: (it["cutoff"], TYPE_ORDER[it["type"]], it["id"]))
    results = {}
    for it in order:
        remaining, got, reasons = it["minutes"], [], []
        blocked = [(p["start"], p["end"]) for p in prot if not allowed(it, p)]
        if it["cutoff"] <= now:
            reasons.append(("past", None, None))
        for day in days:
            if remaining <= 0 or day["start"] >= it["cutoff"]:
                break
            day_placed = False
            while remaining > 0:
                cap_left = n["cap"] - day["used"]
                if it["type"] == "oa" and len(day["oas"]) >= o["max_oas_per_day"]:
                    reasons.append(("oa_limit", day, day["oas"][0]))
                    break
                need = remaining if not it["splittable"] else min(remaining, o["min_block_minutes"])
                if cap_left < need or cap_left <= 0:
                    reasons.append(("cap", day, None))
                    break
                busy = fixed_padded + [(b["s"] - buf, b["e"] + buf) for b in placed] + blocked
                end = min(day["end"], it["cutoff"])
                block = None
                for gs, ge in _subtract(day["start"], end, busy):
                    s = _ceil_grid(gs, slot, tz)
                    length = _mins(s, ge)
                    if not it["splittable"]:
                        if length >= remaining:
                            block = (s, remaining)
                            break
                        continue
                    limit = min(length, cap_left, o["max_block_minutes"])
                    if remaining <= limit:
                        chunk = remaining
                    else:
                        chunk = (limit // slot) * slot
                    if chunk > 0 and chunk >= min(o["min_block_minutes"], remaining):
                        block = (s, chunk)
                        break
                if block is None:
                    if not day_placed:
                        code, p = _why_no_gap(day, end, it, prot, allowed)
                        reasons.append((code, day, p))
                    break
                s, m = block
                b = {"s": s, "e": s + timedelta(minutes=m), "item": it, "day": day}
                placed.append(b)
                got.append(b)
                day["blocks"].append(b)
                day["used"] += m
                if it["type"] == "oa":
                    day["oas"].append(it)
                remaining -= m
                day_placed = True
                if not it["splittable"]:
                    break

        sched = it["minutes"] - remaining
        status = "scheduled" if remaining <= 0 else ("partial" if got else "impossible")
        results[it["id"]] = {"id": it["id"], "status": status, "required_minutes": it["minutes"],
                             "scheduled_minutes": sched, "shortfall_minutes": max(remaining, 0),
                             "title": it["title"], "type": it["type"],
                             "deadline": _iso(it["deadline"], tz)}
        if status != "scheduled":
            flags.append(_flag(it, status, sched, reasons, n, prot))

    # Number the parts per assessment in time order.
    for it in items:
        mine = sorted((b for b in placed if b["item"] is it), key=lambda b: b["s"])
        for i, b in enumerate(mine, 1):
            b["part"] = f"{i}/{len(mine)}"

    out_days = []
    for day in days:
        touched = [p for p in prot if p["start"] < day["bed"] and p["end"] > day["wake"]]
        exams_today = [x for x in n["exams"] if day["wake"] <= x["start"] < day["bed"]]
        out_days.append({
            "date": day["date"].isoformat(),
            "weekday": WEEKDAYS[day["date"].weekday()],
            "planned_minutes": day["used"],
            "cap_minutes": n["cap"],
            "protected_for": min(touched, key=lambda p: p["end"])["exam"]["id"] if touched else None,
            "protected_for_title": min(touched, key=lambda p: p["end"])["exam"]["title"] if touched else None,
            "protected_until": _iso(min(p["end"] for p in touched), tz)
            if touched and min(p["end"] for p in touched) < day["end"] else None,
            "blocks": [{"start": _iso(b["s"], tz), "end": _iso(b["e"], tz),
                        "assessment_id": b["item"]["id"], "title": b["item"]["title"],
                        "type": b["item"]["type"], "part": b["part"]}
                       for b in sorted(day["blocks"], key=lambda b: (b["s"], b["item"]["id"]))],
            "fixed": [{"start": _iso(x["start"], tz), "end": _iso(x["end"], tz),
                       "title": x["title"], "kind": "exam"}
                      for x in sorted(exams_today, key=lambda x: (x["start"], x["id"]))],
        })

    return {
        "version": VERSION,
        "timezone": str(req["timezone"]),
        "now": _iso(now, tz),
        "days": out_days,
        "assessments": [results[it["id"]] for it in sorted(items, key=lambda it: it["id"])],
        "flags": flags,
        "summary": None,
    }


def _why_no_gap(day, end, it, prot, allowed):
    """Was the day's usable span fully inside a protected window this item can't use?"""
    for p in prot:
        if not allowed(it, p) and p["start"] <= day["start"] and p["end"] >= end:
            return "protected", p
    return "no_gap", None


def _flag(it, status, sched, reasons, n, prot):
    tz, o = n["tz"], n["opts"]
    parts, seen = [], set()
    for code, day, other in reasons:
        key = (code, day["date"] if day else None)
        if key in seen:
            continue
        seen.add(key)
        if code == "past":
            parts.append("its deadline (minus the deadline buffer) has already passed")
        elif code == "oa_limit":
            parts.append(f"{_fmt_day(day['wake'], tz)} already holds {other['title']} "
                         f"(max_oas_per_day = {o['max_oas_per_day']})")
        elif code == "protected":
            p = other
            parts.append(f"{_fmt_day(day['wake'], tz)} is protected for {p['exam']['title']}")
        elif code == "cap":
            parts.append(f"{_fmt_day(day['wake'], tz)} is at the daily cap")
        else:
            parts.append(f"{_fmt_day(day['wake'], tz)} has no free gap long enough")
    codes = [r[0] for r in reasons]
    rule = RULE_FOR[max(dict.fromkeys(codes), key=codes.count)] if codes else 9
    if not parts:
        parts.append("there is no awake time before its deadline")
    why = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]

    fixes = []
    if "oa_limit" in codes:
        fixes.append(f"Set options.max_oas_per_day to {o['max_oas_per_day'] + 1}")
    if "cap" in codes:
        fixes.append("raise max_study_hours_per_day")
    if "protected" in codes:
        who = it["title"][:-3] if it["title"].endswith(" OA") else "for one"
        ends = [p["exam"]["end"] for c, _, p in reasons if c == "protected"]
        when = _fmt_dt(max(ends) + timedelta(minutes=o["buffer_minutes"]), tz)
        fixes.append(f"ask {who} for an extension past {when}" if who != "for one"
                     else f"ask for an extension past {when}")
    if not fixes:
        fixes.append("Start earlier, lower estimated_hours, or ask for an extension")
    fix = fixes[0] if len(fixes) == 1 else ", ".join(fixes[:-1]) + ", or " + fixes[-1]
    fix = fix[0].upper() + fix[1:] + "."

    if status == "impossible":
        msg = (f"{it['title']} ({it['minutes']} min) must end by {_fmt_dt(it['cutoff'], tz)}. "
               f"{why[0].upper() + why[1:]}.")
    else:
        msg = (f"{it['title']} got {sched} of {it['minutes']} min before "
               f"{_fmt_dt(it['cutoff'], tz)}. {why[0].upper() + why[1:]}.")
    return {"code": "IMPOSSIBLE" if status == "impossible" else "PARTIAL",
            "assessment_id": it["id"], "rule": rule, "message": msg, "fix": fix}


def _overload_flags(n, days, fixed_padded, flags):
    """Rule 11: coarse check of total work due by each cutoff vs free capped time."""
    tz = n["tz"]
    for cutoff in sorted({it["cutoff"] for it in n["items"]}):
        work = sum(it["minutes"] for it in n["items"] if it["cutoff"] <= cutoff)
        free = 0
        for day in days:
            if day["start"] >= cutoff:
                break
            gaps = _subtract(day["start"], min(day["end"], cutoff), fixed_padded)
            free += min(sum(_mins(s, e) for s, e in gaps), n["cap"])
        if work > free:
            flags.append({
                "code": "OVERLOAD", "assessment_id": None, "rule": 11,
                "message": (f"{work} min of work is due by {_fmt_dt(cutoff, tz)} but only "
                            f"about {free} free min (at the daily cap) exist before then."),
                "fix": "Raise max_study_hours_per_day, lower estimates, or ask for an extension.",
            })
