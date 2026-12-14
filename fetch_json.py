#!/usr/bin/env python3
"""Збирає графік усіх черг у data.json (для віджета)."""
import json
import sys

import poe_schedule as p

QUEUES = [f"{a}.{b}" for a in range(1, 7) for b in (1, 2)]


def main():
    for source, html in p.fetch_pages():
        date = p.parse_schedule_date(html)
        queues = {}
        for q in QUEUES:
            st = p.extract_states(html, q)
            if st:
                queues[q] = "".join({"on": "1", "off": "0", "switch": "2"}[s] for s in st)
        if date and queues:
            data = {
                "date": date.isoformat(),
                "site_updated": p.parse_updated(html),
                # 48 символів на чергу, по 30 хв з 00:00: 1 = світло є, 0 = немає, 2 = перемикання
                "queues": queues,
            }
            with open("data.json", "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            print(f"OK: {source}, {date}, черг: {len(queues)}")
            return
        print(f"[!] {source}: даних не знайдено", file=sys.stderr)
    sys.exit(1)  # щоб Actions позначив запуск як невдалий


if __name__ == "__main__":
    main()
