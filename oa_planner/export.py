"""Pure renderers for a plan dict: plain text and iCalendar (.ics)."""
from __future__ import annotations

import textwrap
from datetime import datetime, timezone

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def _hours(m: int) -> str:
    if m % 60 == 0:
        return f"{m // 60}h"
    if m % 30 == 0:
        return f"{m / 60:g}h"
    return f"{m // 60}h{m % 60:02d}"


def _human(d: datetime) -> str:
    return f"{WEEKDAYS[d.weekday()]} {d:%b} {d.day} {d:%H:%M}"


def to_text(plan: dict) -> str:
    now = _dt(plan["now"])
    lines = [f"Study plan ({plan['timezone']}), made {_human(now)}", ""]
    for f in plan["flags"]:
        body = f"!! {f['message']} Fix: {f['fix']}"
        lines += textwrap.wrap(body, 76, subsequent_indent="   ")
    if plan["flags"]:
        lines.append("")
    for d in plan["days"]:
        day = _dt(d["date"] + "T00:00")
        head = f"{WEEKDAYS[day.weekday()]} {day:%b} {day.day}".ljust(11)
        head += f" ({_hours(d['planned_minutes'])} of {_hours(d['cap_minutes'])})"
        if d["protected_for"]:
            head += f"  protected for {d.get('protected_for_title') or d['protected_for']}"
            if d.get("protected_until"):
                head += f" until {_dt(d['protected_until']):%H:%M}"
        lines.append(head)
        rows = [(b["start"], f"  {_dt(b['start']):%H:%M}-{_dt(b['end']):%H:%M}  {b['title']}"
                 + (f" ({b['part']})" if b["part"] != "1/1" else "")) for b in d["blocks"]]
        rows += [(x["start"], f"  {_dt(x['start']):%H:%M}-{_dt(x['end']):%H:%M}  [exam] {x['title']}")
                 for x in d["fixed"]]
        if not rows:
            rows = [("", "  (nothing planned)")]
        lines += [r for _, r in sorted(rows)]
    return "\n".join(lines) + "\n"


def _esc(s: str) -> str:
    return (s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))


def _fold(line: str) -> str:
    """RFC 5545 line folding at 75 octets."""
    out, b = [], line.encode()
    while len(b) > 75:
        cut = 75 if not out else 74
        while cut > 0 and (b[cut] & 0xC0) == 0x80:  # don't split a UTF-8 char
            cut -= 1
        out.append(b[:cut].decode())
        b = b[cut:]
    out.append(b.decode())
    return "\r\n ".join(out)


def _utc(s: str) -> str:
    return _dt(s).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def to_ics(plan: dict, alarm_minutes: int = 15) -> str:
    """One VEVENT per planned block, UTC times. Fixed exams are left out."""
    due = {a["id"]: a.get("deadline") for a in plan["assessments"]}
    stamp = _utc(plan["now"])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//starwish-planner//EN",
             "CALSCALE:GREGORIAN"]
    for d in plan["days"]:
        for b in d["blocks"]:
            n = b["part"].split("/")[0]
            title = b["title"] + (f" ({b['part']})" if b["part"] != "1/1" else "")
            desc = (f"Due {_human(_dt(due[b['assessment_id']]))}. " if due.get(b["assessment_id"]) else "")
            desc += "Planned by the assessment planner."
            lines += ["BEGIN:VEVENT", f"UID:{b['assessment_id']}-{n}@planner",
                      f"DTSTAMP:{stamp}", f"DTSTART:{_utc(b['start'])}", f"DTEND:{_utc(b['end'])}",
                      f"SUMMARY:{_esc(title)}", f"DESCRIPTION:{_esc(desc)}",
                      "BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:-PT{alarm_minutes}M",
                      f"DESCRIPTION:{_esc(title)}", "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(l) for l in lines) + "\r\n"
