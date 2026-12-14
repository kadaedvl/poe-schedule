#!/usr/bin/env python3
"""
Графік відключень Полтаваобленерго (poe.pl.ua) для заданої черги.
    pip install requests tzdata
    py poe_schedule.py          # черга 5.1
    py poe_schedule.py 3.2      # інша черга

Клітинки графіка на сайті (по 30 хв):
    gpv-s1 – світло є
    gpv-s2 – світла немає
    gpv-s3 – час перемикань, світла може не бути
"""
import json
import re
import sys
from datetime import datetime, timedelta

import requests

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Kyiv")
except Exception:  # немає tzdata
    try:
        from zoneinfo import ZoneInfo
        TZ = ZoneInfo("Europe/Kiev")
    except Exception:
        TZ = None  # використаємо локальний час ПК

DYNAMIC_URL = "https://www.poe.pl.ua/customs/dynamicgpv-info.php"
STATIC_URL = "https://www.poe.pl.ua/customs/newgpv-info.php"

HEADERS = {
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "Accept-Language": "uk,en;q=0.9",
    "Cache-Control": "no-cache",
    "X-Requested-With": "XMLHttpRequest",
    "Referer": "https://www.poe.pl.ua/",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
}

MONTHS = {
    "січня": 1, "лютого": 2, "березня": 3, "квітня": 4, "травня": 5,
    "червня": 6, "липня": 7, "серпня": 8, "вересня": 9, "жовтня": 10,
    "листопада": 11, "грудня": 12,
}
STATE = {"gpv-s1": "on", "gpv-s2": "off", "gpv-s3": "switch"}
LABEL = {
    "on": "світло є",
    "off": "НЕМАЄ світла",
    "switch": "перемикання (світла може не бути)",
}


def now_kyiv() -> datetime:
    return datetime.now(TZ) if TZ else datetime.now()


def parse_schedule_date(html: str):
    block = re.search(r"<div[^>]+gpvinfodetail[^>]*>([\s\S]*?)<table", html, re.I)
    text = block.group(1) if block else html
    m = re.search(r"(\d{1,2})\s+(" + "|".join(MONTHS) + r")\s+(\d{4})", text, re.I)
    if m:
        return datetime(int(m[3]), MONTHS[m[2].lower()], int(m[1])).date()
    m = re.search(r"(\d{1,2})\.(\d{2})\.(\d{4})", text)
    if m:
        return datetime(int(m[3]), int(m[2]), int(m[1])).date()
    return None


def parse_updated(html: str):
    m = re.search(r"Оновлено:\s*([^<]+)", html)
    return m.group(1).strip() if m else None


def extract_states(html: str, queue: str):
    """48 станів ('on'/'off'/'switch') для черги або None."""
    q = queue.replace(" ", "").replace(",", ".").replace("-", ".")
    for row in re.findall(r"<tr[\s\S]*?</tr>", html):
        # рядок черги: <td class="gpv-q" title="Черга 5, підчерга 1">5.1</td>
        if re.search(r'<td class="gpv-q"[^>]*>\s*' + re.escape(q) + r"\s*</td>", row):
            classes = re.findall(r'<td class="gpv-c (gpv-s[123])\b', row)
            if len(classes) == 48:
                return [STATE[c] for c in classes]
            print(f"[!] Для {q} знайдено {len(classes)} клітинок замість 48", file=sys.stderr)
            return None
    return None


def fetch_pages():
    try:
        r = requests.get(DYNAMIC_URL, headers=HEADERS, timeout=15)
        r.raise_for_status()
        yield "dynamicgpv", r.text
    except requests.RequestException as e:
        print(f"[!] dynamicgpv: {e}", file=sys.stderr)

    today = now_kyiv().strftime("%d-%m-%Y")
    try:
        r = requests.post(
            STATIC_URL,
            data={"seldate": json.dumps({"date_in": today})},
            headers={**HEADERS, "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8"},
            timeout=15,
        )
        r.raise_for_status()
        yield "newgpv", r.text
    except requests.RequestException as e:
        print(f"[!] newgpv: {e}", file=sys.stderr)


def hhmm(i: int) -> str:
    m = (i * 30) % 1440
    return f"{m // 60:02d}:{m % 60:02d}"


def group(states):
    out, start = [], 0
    for i in range(1, 49):
        if i == 48 or states[i] != states[start]:
            out.append((start, i, states[start]))
            start = i
    return out


def fmt_left(delta: timedelta) -> str:
    h, m = divmod(max(int(delta.total_seconds() // 60), 0), 60)
    return f"{h} год {m} хв" if h else f"{m} хв"


def main():
    queue = sys.argv[1] if len(sys.argv) > 1 else "5.1"
    now = now_kyiv()
    today = now.date()

    states, updated = None, None
    for source, html in fetch_pages():
        d = parse_schedule_date(html)
        if d != today:
            print(f"[i] {source}: графік на {d}, а сьогодні {today} — пропускаю")
            continue
        states = extract_states(html, queue)
        if states:
            updated = parse_updated(html)
            print(f"[i] джерело: {source}" + (f", оновлено: {updated}" if updated else ""))
            break

    if not states:
        print(f"Черга {queue}: графіка на сьогодні не знайдено (або відключень не заплановано).")
        return

    intervals = group(states)
    print(f"\nЧерга {queue}, {today:%d.%m.%Y}")
    for s, e, st in intervals:
        print(f"  {hhmm(s)} – {hhmm(e) if e < 48 else '24:00'}  {LABEL[st]}")

    idx = (now.hour * 60 + now.minute) // 30
    cur_i = next(k for k, iv in enumerate(intervals) if iv[0] <= idx < iv[1])
    cur = intervals[cur_i]
    print(f"\nЗараз ({now:%H:%M}): {LABEL[cur[2]]}")

    def at(i):  # момент часу за номером слота
        base = now.replace(hour=0, minute=0, second=0, microsecond=0)
        return base + timedelta(minutes=30 * i)

    rest = intervals[cur_i + 1:]
    if cur[2] == "on":
        nxt = next((iv for iv in rest if iv[2] == "off"), None)
        if nxt:
            print(f"Наступне відключення: з {hhmm(nxt[0])} (через {fmt_left(at(nxt[0]) - now)})")
            print("  (відключення може статися впродовж 30 хв після цього часу)")
        else:
            print("До кінця доби відключень більше немає.")
    else:
        # зараз вимкнено або перемикання: шукаємо, коли знову буде світло
        sw = next((iv for iv in rest if iv[2] == "switch"), None) if cur[2] == "off" else cur
        on = next((iv for iv in rest if iv[2] == "on"), None)
        if sw:
            end = sw[1]
            print(f"Світло має з'явитись між {hhmm(sw[0])} та {hhmm(end)} "
                  f"(через {fmt_left(at(sw[0]) - now) if cur[2]=='off' else '0 хв'} – {fmt_left(at(end) - now)})")
        elif on:
            print(f"Світло має з'явитись о {hhmm(on[0])} (через {fmt_left(at(on[0]) - now)})")
        else:
            print("До кінця доби світла вже не буде за графіком.")


if __name__ == "__main__":
    main()
