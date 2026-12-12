"""Read public venue pages on every request. All filtering stays local."""
import asyncio
from datetime import datetime, time, timedelta
from decimal import Decimal
import re
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup


CINEMA = r"\b(movies?|films?|cinema|screenings?|showtimes?)\b|電影|睇戲"
START_TIME = r"\b(from|after|before|at|by)\s+(\d{1,2})(?::(\d\d))?\s*(am|pm)?\b"
PARTY = r"\bfor (one|two|three|four|[1-9]\d?)\b(?!\.\d|\s*(?:pounds?|gbp)\b)"
AMOUNT = r"\d+(?:\.\d{1,2})?"
BUDGET = (rf"(?:£|\bgbp|\b(?:under|up to|below|max|at most|less than)\s+)\s*{AMOUNT}\b|"
          rf"\b{AMOUNT}\s*(?:pounds?|gbp)\b|\bfree\b")
UNSUPPORTED_KIND = (r"\b(jazz|concerts?|gigs?|music|comedy|stand[- ]?up|opera|ballet|dance|"
                    r"festivals?|workshops?|exhibitions?|museums?|sports?|football|markets?)\b")

LONDON = ZoneInfo("Europe/London")
SHOW = "https://lyric.co.uk/shows/cinderella-2026/"
SCHEDULE = SHOW + "book-now/"
VUE = "https://www.myvue.com/cinema/westfield/whats-on"
HEADERS = {"User-Agent": "MerryShipmas/1.0 (public source verification)",
           "Accept": "text/html,application/xhtml+xml"}


def _text(element):
    return " ".join(element.stripped_strings) if element else ""


async def _page(client, url):
    response = await client.get(url)
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser")


async def find_events(text, *, area):
    words = text.casefold()
    film = re.search(CINEMA, words)
    if area not in {"White City", "Shepherd’s Bush", "Hammersmith"}:
        finder = "https://www.myvue.com/" if film else "https://www.visitengland.com/"
        return ("I can only check events around White City, Shepherd’s Bush and Hammersmith. "
                f"For other areas in England, try {finder}")
    if kind := re.search(UNSUPPORTED_KIND, words):
        return (f"I can't verify {kind[0]} listings here. I can check a local theatre schedule "
                "or point you to the cinema. For more events, try https://www.visitlondon.com/")
    requested = datetime.now(LONDON)
    async with httpx.AsyncClient(timeout=7, headers=HEADERS, follow_redirects=True) as client:
        if film:
            try:
                page = await _page(client, VUE)
            except httpx.HTTPError:
                return f"I couldn't reach the cinema listings. Please check Vue Westfield directly. {VUE}"
            if "Vue Westfield" not in _text(page.title):
                return f"I couldn't verify the cinema page. Please check Vue Westfield directly. {VUE}"
            return (f"I checked Vue Westfield at {datetime.now(LONDON):%d %b %Y %H:%M %Z} "
                    f"but couldn't verify a film time. Select your date on the cinema site. {VUE}")
        try:
            schedule, show = await asyncio.gather(_page(client, SCHEDULE), _page(client, SHOW))
        except httpx.HTTPError:
            return f"I couldn't verify the Lyric listings online. Check the theatre directly. {SCHEDULE}"

    party = re.search(PARTY, words)
    counts = {"one": 1, "two": 2, "three": 3, "four": 4}
    people = int(counts.get(party[1], party[1])) if party else 1
    budget = re.search(BUDGET, words)
    limit = None
    if budget:
        limit = 0 if budget[0] == "free" else Decimal(re.search(AMOUNT, budget[0])[0])
    now = datetime.now(LONDON)
    venue = _text(schedule.select_one(".site-footer__venue p"))
    unavailable = f"I couldn't verify the full schedule or prices. Check the theatre directly. {SCHEDULE}"
    rows = schedule.select("li.event-instance")
    if not rows or "Lyric Hammersmith Theatre" not in venue or any(
        "Cinderella" not in _text(page.title) for page in (show, schedule)
    ):
        return unavailable
    fees = " ".join(_text(show).split())
    basket = re.search(r"£(\d+(?:\.\d{1,2})?) per basket", fees)
    if not basket:
        return unavailable
    fee = Decimal(basket[1])
    tonight_only = re.search(r"(only|just) (for )?tonight|tonight only|只限今晚", words)
    tomorrow = "tomorrow" in words or "聽日" in words
    user_time = re.search(START_TIME, words)
    if user_time:
        relation, hour, minute, meridiem = user_time.groups()
        hour = int(hour) % 12 + (12 if meridiem == "pm" else 0) if meridiem else int(hour)
        target = time(hour, int(minute or 0))
    candidates = []
    incomplete = False
    for row in rows:
        if row.select_one(".booking-button--sold-out, .booking-button--cancelled"):
            continue
        if re.search(r"school performance|sold out|cancelled", _text(row.select_one(".event-instance__type")), re.I):
            continue
        try:
            date_time = row["data-instance-date"] + "T" + row["data-instance-time"]
            start = datetime.fromisoformat(date_time).replace(tzinfo=LONDON)
        except (KeyError, ValueError):
            incomplete = True
            continue
        tonight = start.date() == requested.date()
        if start <= now or start > requested + timedelta(hours=48):
            continue
        if tomorrow and start.date() != requested.date() + timedelta(days=1):
            continue
        if not tonight and tonight_only:
            continue
        if user_time:
            clock = start.time()
            if not {"from": clock >= target, "after": clock > target, "at": clock == target,
                    "before": clock < target, "by": clock <= target}[relation]:
                continue
        elif tonight and start.time() < time(18):
            continue
        band = _text(row.select_one(".event-instance__bands.desktop .event-instance__band"))
        prices = re.fullmatch(r"£(\d+(?:\.\d{1,2})?)(?: - £[\d.]+)? \+ £([\d.]+) restoration levy",
                              " ".join(band.split()), re.I)
        if not prices or Decimal(prices[2]) != fee:
            incomplete = True
            continue
        price = Decimal(prices[1])
        total = price * people + fee
        if limit is not None and total > limit:
            continue
        link = row.select_one("a[data-booking-btn][href]")
        if not link or not re.fullmatch(r"https://lyric\.co\.uk/book-online/\d+/?", link["href"]):
            incomplete = True
            continue
        booking = link["href"]
        status = "Last few listed. " if row.select_one(".booking-button--last-few") else ""
        candidates.append((start, price, total, status, booking))

    if incomplete and not any(start.date() == requested.date() for start, *_ in candidates):
        return unavailable
    if candidates:
        start, price, total, status, booking = min(candidates)
        when = "Tonight" if start.date() == requested.date() else "No match tonight. Another date"
        if tomorrow:
            when = "Tomorrow"
        rest = ""
        if re.search(r"exhausted|tired|low[- ]energy|drained|worn out|no energy|攰", words):
            rest = "Keep it to one stop and head straight home afterwards. "
        return (f"{when} · Cinderella · {start:%d %b %Y at %H:%M} London time\n{venue}\n"
                f"From £{total} ({people} × £{price} + £{fee} per order). "
                f"{status}Seats and lowest price still need confirmation.\n"
                f"Check and book before leaving, then aim to arrive 15 minutes early. {rest}{booking}\n"
                f"Checked {now:%d %b %Y %H:%M %Z} · {SCHEDULE} · {SHOW}")
    return f"No match in the Cinderella schedule at Lyric Hammersmith. Checked {now:%d %b %Y %H:%M %Z} · {SCHEDULE}"
