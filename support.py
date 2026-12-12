"""Verify one local candidate against the practice and its independent regulator."""
import asyncio
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
import httpx


SERVICE = "https://parkvieww12.co.uk/services/social-prescribing/"
CONTACT = "https://parkvieww12.co.uk/contact-us/"
CQC = "https://www.cqc.org.uk/location/1-4445962348"
NHS = "https://www.nhs.uk/nhs-services/mental-health-services/"
CLINIC = "Parkview Practice (Dr Hasan & Associates)"
RATING = r"(Outstanding|Good|Requires improvement|Inadequate)\b"
DATE = r"(\d{1,2} [A-Z][a-z]+ \d{4})\b"


def _field(page, selector):
    element = page.select_one(selector)
    if element is None:
        raise ValueError("Missing source field")
    return " ".join(element.get_text(" ", strip=True).split())


def _read(pattern, value):
    match = re.search(pattern, value)
    if not match:
        raise ValueError("Unrecognised source field")
    return match[1]


def _verify(service, contact, regulator, *, words):
    # Several practices share this address. Match the provider as well as the site.
    details = _field(service, ".entry-content")
    reception = _field(contact, ".entry-content")
    address = _field(regulator, ".service-header__contact-info--address")
    if not (
        _field(service, "title") == f"Social prescribing – {CLINIC}"
        and _field(contact, "title") == f"Contact us – {CLINIC}"
        and _field(regulator, "h1.service-header__title") == "Parkview Practice"
        and _field(regulator, ".service-header__provided-by a") == "Dr Samia Hasan"
        and all(part in reception and part in address
                for part in ("Cranston Court", "56 Bloemfontein Road", "W12 7FG"))
        and "White City Station" in reception
        and all(part in details for part in (
            "social prescribing link workers", "lonely or isolated", "Patients can refer themselves"
        ))
    ):
        raise ValueError("Service or site not confirmed")
    phone = _read(r"Reception:\s*(020\d{8})\b", reception)
    overall = _read(r"Overall\s*:\s*" + RATING, _field(regulator, ".service-header__overall-rating"))
    report = _read("Report published: " + DATE, _field(regulator, ".location-overview-meta"))
    review = _read("Latest review: " + DATE, _field(regulator, ".service-overview-meta"))
    groups = {}
    for row in regulator.select("li.rating"):
        title = _field(row, ".rating__title").split(" (")[0]
        groups[title] = _read("^" + RATING, _field(row, ".rating__value"))
    mental = groups["People experiencing poor mental health"]
    working = groups["Working age people"]
    rating = (
        f"Care Quality Commission (CQC) clinic rating, report published {report}, reviewed {review}. "
        f"Overall {overall}. Mental health group {mental}. Working age group {working}. "
        "This covers the practice. No separate rating for social prescribing or user review "
        "count was verified."
    )
    if re.search(r"\b(highly|well|top|best|good|positive|excellent|great)[- ]"
                 r"(rated|reviewed|ratings?|reviews?)\b|好評", words):
        return (f"No match for a positively rated service in the source I checked. {rating}\n"
                f"[CQC]({CQC}) · [Find other services]({NHS})")
    return (
        f"{CLINIC} · 56 Bloemfontein Road, London W12 7FG, near White City Station.\n"
        "Patients who feel lonely or isolated can self-refer to a social prescribing "
        f"link worker. Call reception on {phone[:3]} {phone[3:7]} {phone[7:]} to ask about fees "
        "and eligibility if you're registered elsewhere. Both are unconfirmed.\n"
        f"{rating}\n"
        f"[Self-referral]({SERVICE}) · [Reception]({CONTACT}) · [CQC]({CQC})"
    )


async def find_support(text, *, area):
    if area not in {"White City", "Shepherd’s Bush", "Hammersmith"}:
        return ("My local support search covers White City, Shepherd’s Bush and Hammersmith. "
                f"For services elsewhere in England, try the NHS directory at {NHS}")
    words = text.casefold()
    headers = {"User-Agent": "MerryShipmas/1.0 (public source verification)",
               "Accept": "text/html,application/xhtml+xml"}
    try:
        async with httpx.AsyncClient(timeout=7, headers=headers) as client:
            responses = await asyncio.gather(*(client.get(url) for url in (SERVICE, CONTACT, CQC)))
        pages = (BeautifulSoup(r.raise_for_status().text, "html.parser") for r in responses)
        answer = _verify(*pages, words=words)
    except (httpx.HTTPError, ValueError, KeyError):
        return f"I couldn't verify the local service and its rating right now. Try the NHS directory at {NHS}"
    if re.search(r"therap|counsell?(ing|or)|psycholog|psychiatr|professional support|輔導|治療師", words):
        answer = ("No match at the White City practice I checked. I could only verify community "
                  f"link workers here. Find NHS talking therapies at {NHS}")
    elif re.search(r"£|\b(free|cheap(er)?|affordable|budget|pounds?|gbp|no[- ]cost|low[- ]cost)\b|"
                   r"\b(under|below|up to|at most|max) \d+|免費|平啲", words):
        answer = ("No match with confirmed fees at the White City practice I checked. "
                  f"Ask about costs at {CONTACT} or try the NHS directory at {NHS}")
    elif re.search(r"non[- ]?patient|unregistered|registered elsewhere|"
                   r"(no|without|not|don't|don’t|isn't|aren't) .{0,20}(register|registration|gp|patient)|"
                   r"\b(child|children|teens?|under[- ]?18|minors?)\b", words):
        answer = ("No match with confirmed eligibility at the White City practice I checked. "
                  f"Ask reception at {CONTACT} or try the NHS directory at {NHS}")
    elif area != "White City":
        answer = (f"I could only check a practice in White City. Access for {area} residents "
                  f"is unconfirmed. For local options, see {NHS}\n{answer}")
    checked = datetime.now(ZoneInfo("Europe/London"))
    return f"{answer}\nChecked {checked:%d %B %Y, %H:%M %Z} (London)."
