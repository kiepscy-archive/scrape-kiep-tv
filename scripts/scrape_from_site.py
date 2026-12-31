import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
from bs4 import BeautifulSoup

URL = "https://kiepscy.org.pl/kiepscy-w-tv/"
TZ = ZoneInfo("Europe/Warsaw")
OUT_FILE = Path("data/emissions.jsonl")


def parse_today_from_site(html: str, today_iso: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")

    container = soup.select_one("#kiepscy-tv-list-container")
    if container and container.get("data-is-nextday") == "1":
        return []

    dynamic_box = soup.select_one(".kiepscy-tv-dynamic-content") or soup
    header_text = " ".join(
        el.get_text(" ", strip=True)
        for el in dynamic_box.select(".kiepscy-tv-header-info")
    )
    if "jutro" in header_text.lower() and "dziś" not in header_text.lower():
        return []

    items = []
    for row in dynamic_box.select(".kiepscy-tv-list .kiepscy-tv-item"):
        time_el = row.select_one(".kiepscy-tv-time")
        link_el = row.select_one(".kiepscy-tv-title a")
        title_el = row.select_one(".kiepscy-tv-title")
        img_el = row.select_one(".kiepscy-tv-logo img")

        time_str = time_el.get_text(strip=True) if time_el else ""
        if not re.match(r"^\d{1,2}:\d{2}$", time_str):
            continue

        full_title = (
            link_el.get_text(" ", strip=True)
            if link_el
            else (title_el.get_text(" ", strip=True) if title_el else "")
        )
        full_title = re.sub(r"\s+", " ", full_title).strip()

        ep_match = re.search(r"\bOdcinek\s+(\d+)\b", full_title, re.IGNORECASE)
        episode_no = int(ep_match.group(1)) if ep_match else None

        clean_title = re.sub(
            r"^\s*Odcinek\s+\d+\s*[-–—:]\s*", "", full_title, flags=re.IGNORECASE
        ).strip()

        href = link_el.get("href", "").strip() if link_el else ""
        src = img_el.get("src", "").strip() if img_el else ""
        logo_file = src.split("?", 1)[0].rsplit("/", 1)[-1] if src else ""

        classes = row.get("class", [])
        if "is-current" in classes:
            status = "current"
        elif "is-past" in classes:
            status = "past"
        else:
            status = "future"

        items.append({
            "date": today_iso,
            "time": time_str,
            "episode_no": episode_no,
            "title": clean_title or full_title,
            "raw_title": full_title,
            "url": href,
            "logo": logo_file,
            "status": status,
        })

    return items


def record_key(row: dict) -> str:
    payload = (
        f"{row['date']}|{row['time']}|{row['episode_no']}|"
        f"{row['title']}|{row['logo']}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def main() -> None:
    now = datetime.now(TZ)
    today_iso = now.strftime("%Y-%m-%d")

    resp = requests.get(
        URL,
        timeout=30,
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://kiepscy.org.pl/",
            "Upgrade-Insecure-Requests": "1",
        }
    )
    resp.raise_for_status()

    rows = parse_today_from_site(resp.text, today_iso)

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    seen = set()
    if OUT_FILE.exists():
        for line in OUT_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                seen.add(rec.get("key") or record_key(rec))

    added = 0
    with OUT_FILE.open("a", encoding="utf-8") as fh:
        for row in rows:
            key = record_key(row)
            if key in seen:
                continue
            row["key"] = key
            row["scraped_at"] = now.isoformat()
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            seen.add(key)
            added += 1

    print(f"date={today_iso} parsed={len(rows)} added={added}")


if __name__ == "__main__":
    main()
