"""One conversation entry for the ACP handler and local simulation."""

import asyncio
from dataclasses import dataclass, field
import os
import re
from time import monotonic

import httpx

from events import BUDGET, CINEMA, PARTY, START_TIME, UNSUPPORTED_KIND, find_events
from planning import HOME, PLAN, choose_tools, free_plan


# https://www.nhs.uk/nhs-services/mental-health-services/where-to-get-urgent-help-for-mental-health/
def _safety(words):
    emergency = ("Call your local emergency number now. In England, call 999 or go to A&E "
                 "now. If you can, ask someone nearby to stay with you and help you call.")
    if re.search(
        r"(can't|cannot|can no longer|unable to|don't think|not sure|unsure|struggling to)"
        r".{0,40}(keep .{0,30}safe|stay safe)|"
        r"\b(in (immediate |real )?danger|not safe|life is at risk|taken an overdose|"
        r"took an overdose|overdosed|about to die)\b|"
        r"\b((is|are|'s|'re) attacking (me|us)|(i'm|i am|we're|we are) being attacked)\b|"
        r"(going to|about to|plan to|will|might|may|want to|intend to|'ll) "
        r"((kill|hurt|harm) (myself|someone)|end my life|take my (own )?life|"
        r"self[- ]harm|commit suicide)|"
        r"(kill myself|hurt myself|end my life|suicidal) (right now|now|tonight)|"
        r"我(想|要|會|就嚟)(自殺|自殘|傷害自己)|我而家唔安全", words
    ):
        return emergency
    urgent = ("For urgent help in England, call NHS 111 and choose the mental health "
              "option. Elsewhere, contact your local urgent mental health service.")
    if re.search(r"urgent (mental health )?(help|support)|mental health crisis", words):
        return urgent + " If you can't stay safe, call your local emergency number now."
    if re.search(
        r"suicid|self[- ]harm|hurt myself|kill myself|want to die|don't want to (live|be here)|"
        r"end it all|end my life|can't go on|unsafe|don't feel safe|disappear|唔想生存|唔想活|想死", words
    ) and not re.search(r"\b(i'm|i am) safe (now|today|at the moment)\b", words):
        return ("I'm glad you told me. Are you safe right now? If you can't stay safe, "
                "call your local emergency number now (999 in England). " + urgent)


@dataclass
class _Context:
    job_rejection: bool = False
    area: str = ""
    areas: dict[str, str] = field(default_factory=dict)
    filters: dict[str, str] = field(default_factory=dict)
    expires: float = 0.0


def _area(words):
    for pattern, name in (
        (r"\b(white city|w12)\b", "White City"),
        (r"\bshepherd'?s bush\b", "Shepherd’s Bush"),
        (r"\b(hammersmith|w6)\b", "Hammersmith"),
        (r"\b(guildford|soho|brighton|manchester|birmingham|oxford|camden|"
         r"paris|[a-z]{1,2}\d{1,2}[a-z]?)\b", "outside"),
    ):
        if re.search(pattern, words):
            return name
    return ""


def _requests(words):
    if not re.search(
        r"\b(find|look for|search|recommend|where|what|show me|want|need|like to|plan|"
        r"looking for|any|nearby|near me|can i|could i|rated|showtimes?|tonight)\b|"
        r"^(support|counsell?ing|therapists?|movies?|films?|events?|activities|cinema)\b|"
        r"搵|睇戲|電影|活動|真人支援|輔導", words
    ):
        return {}
    support = re.search(
        r"\b((rated|local|nearby|human|professional|community) support|"
        r"support (services?|near|in|with)|therapists?|counsell?ing|counsell?ors?|"
        r"find (me )?(some )?support)\b|真人支援|輔導", words
    )
    events = re.search(
        rf"{CINEMA}|{UNSUPPORTED_KIND}|活動|"
        r"\b(find (?:me )?somewhere to go|(?:where can i go|what can i do) "
        r"(?:near|around|in|tonight|tomorrow)|"
        r"something to do|plan something|what's on|theatre|theater|a play|a show|plays|shows|"
        r"activities|activity|events?|get out of the house|go out)\b", words
    )
    if support and events:
        # Split between the two requests, keeping prices and times with their own clause.
        first, second = ("support", "events") if support.start() < events.start() else ("events", "support")
        left, right = sorted((support, events), key=lambda match: match.start())
        separator = re.search(r"\band\b|\bplus\b|[,.;+&]|同埋", words[left.end():right.start()])
        cut = left.end() + separator.end() if separator else right.start()
        return {first: words[:cut], second: words[cut:]}
    if support:
        return {"support": words}
    return {"events": words} if events else {}


def _filters(words, previous):
    # Keep only recognised constraints for follow-ups, never the original message.
    keep = []
    for pattern in (
        rf"{CINEMA}|{UNSUPPORTED_KIND}|\b(play|show(?!\s+me\b)|theatre|theater|"
        r"therapist|counsell?ing|counsell?or)s?\b",
        r"\b(highly rated|well[- ]reviewed|rated)\b",
        r"\b((?:only|just) (?:for )?tonight|tonight only|tonight|tomorrow)\b|只限今晚|聽日",
        START_TIME, BUDGET, PARTY,
    ):
        if match := re.search(pattern, words) or re.search(pattern, previous):
            keep.append(match[0])
    return " ".join(keep)


async def _lookup(intent, text, area, deadline):
    if not area:
        return f"Which town or first part of a postcode should I check for {intent}?"
    # Local adapters parse the request on-device. Only public source URLs go online.
    remaining = deadline - monotonic()
    if remaining > 0:
        try:
            async with asyncio.timeout(remaining):
                if intent == "support":
                    from support import find_support
                    return await find_support(text, area=area)
                return await find_events(text, area=area)
        except Exception:
            # A provider failure should neither expose request data nor block a reply.
            pass
    if intent == "support":
        return ("I couldn't verify local support and ratings right now. "
                "You can check https://www.nhs.uk/nhs-services/mental-health-services/")
    return ("I couldn't verify a current event right now. "
            "You can check the theatre directly at https://lyric.co.uk/")


def _comfort(words, context):
    if re.search(r"job|interview|application", words) and re.search(
        r"didn't get|rejected|turned down|failure|didn't make|unsuccessful", words
    ):
        context.job_rejection = True
        return ("I'm sorry you didn't get the job. It hurts when a rejection makes you "
                "doubt yourself. That one decision doesn't define your worth.")
    if context.job_rejection and re.search(r"\b(it|that|failure|replaying|interview)\b", words):
        return ("That rejection is still weighing on you. It's okay to feel disappointed "
                "about the job for as long as you need.")
    if re.search(r"\bfailure\b|worthless|not good enough", words):
        return "It hurts to feel like you've fallen short. You still deserve kindness."
    if re.search(r"lonely|alone|left out", words):
        return "Feeling so alone can really hurt. I'm glad you told me."
    if "bad day" in words:
        return "I'm sorry today has been so hard. Let's take it a little at a time."
    if "rough week" in words:
        return "I'm sorry it's been such a rough week."
    if re.search(r"\blow\b|\bsad\b|feeling down", words):
        return "I'm sorry you're feeling so low."
    return "I'm here with you. You can take your time."


async def _listen(text, fallback, deadline, transport):
    if os.getenv("ENABLE_ASI_COMFORT") != "1":
        return fallback
    key = os.getenv("ASI_ONE_API_KEY")
    remaining = min(10, deadline - monotonic())
    if not key or remaining <= 0:
        return fallback
    # Stateless Chat Completions, no tools, web search or session identifiers.
    prompt = ("Offer brief non-clinical emotional support in the user's language. Reflect "
              "what happened and how they feel. Don't endorse self-criticism. Listen only. "
              "No advice, questions, diagnosis, links, tools, or promises of intervention.")
    try:
        async with asyncio.timeout(remaining), httpx.AsyncClient(
            timeout=remaining, transport=transport, trust_env=False
        ) as client:
            response = await client.post(
                "https://api.asi1.ai/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": "asi1", "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text},
                ]},
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            answer = choice["message"]["content"].strip()
            if choice["finish_reason"] == "stop" and answer and not re.search(r"[?？]|https?://", answer):
                return answer
    except (TimeoutError, httpx.HTTPError, ValueError, LookupError, TypeError, AttributeError):
        pass
    return fallback


class Conversation:
    def __init__(self, *, model_transport=None):
        self._model_transport = model_transport
        self._sessions = {}

    def end(self, sender, session):
        self._sessions.pop((sender, session), None)

    def _context(self, sender, session):
        if not sender or not session:
            return _Context()
        now = monotonic()
        for key, context in list(self._sessions.items()):
            if context.expires <= now:
                self._sessions.pop(key)
        context = self._sessions.setdefault((sender, session), _Context())
        context.expires = now + 900
        return context

    async def reply(self, text, *, sender=None, session=None, deadline=None):
        limit = monotonic() + 14
        if deadline is not None:
            limit = min(limit, deadline)
        words = text.casefold().replace("’", "'")
        if guidance := _safety(words):
            return guidance
        context = self._context(sender, session)
        area = _area(words)
        context.area = area or context.area
        listen = re.search(
            r"(just|only) ((need|want) (someone|you) to )?listen|just (want to )?vent|no advice|只想傾|"
            r"\b(cancel|forget|stop|skip|drop) (?:my |the |that |this )?(?:plans?|planning)\b", words
        )
        # A declined plan is not a new request or a change to a previous search.
        positive = re.sub(
            r"\b((don't|do not|would rather not) (want|need|find|plan|recommend|go|look|suggest)|"
            r"no (events?|activities|movies?|films?|plans?|shows?|support))\b.*?(?=[.,;!?]|\bbut\b|$)",
            "", words,
        )
        requests = {} if listen else _requests(positive)
        planning = not listen and re.search(PLAN, positive)
        tools = {}
        if planning or requests:
            tools = await choose_tools(text, limit, self._model_transport)
        if "find_support" in tools and re.search(r"\b(support|human|real person|someone to talk to)\b", positive):
            requests.setdefault("support", positive)
        if planning:
            if re.search(HOME, words):
                requests.pop("events", None)
            elif area and ("find_events" in tools or "support" not in requests):
                requests.setdefault("events", positive)
        prefix = ""
        if re.search(r"feel(ing)? (low|sad|down|alone|lonely)|didn't get the job|rough week|bad day", words):
            prefix = _comfort(words, context) + "\n\n"
        if planning and not (area or context.area) and "support" not in requests:
            requests.pop("events", None)
        if planning and not requests:
            context.areas.clear()
            context.filters.clear()
            return prefix + free_plan(words, **tools.get("plan", {}))
        if not listen and positive == words and not requests and (area or re.search(
            rf"{START_TIME}|{BUDGET}|{PARTY}|\b(cheaper|what about|how about|tomorrow|tonight)\b|平啲", words
        )):
            pending = [intent for intent, place in context.areas.items() if not place]
            requests = dict.fromkeys(pending or context.filters, words)
        if requests:
            areas = {}
            for intent, clause in requests.items():
                # Another venue's location doesn't tell us where home is.
                shared = "" if re.search(r"\b(near|around) (my )?home\b", clause) else area
                areas[intent] = _area(clause) or shared or context.areas.get(intent, "" if area else context.area)
            context.areas = areas
            context.filters = {
                intent: _filters(clause, context.filters.get(intent, ""))
                for intent, clause in requests.items()
            }
            if not any(context.areas.values()):
                return prefix + "Which town, neighbourhood or first part of a postcode should I check?"
            results = await asyncio.gather(*(
                _lookup(intent, f"{clause} {context.filters[intent]}", context.areas[intent], limit)
                for intent, clause in requests.items()
            ))
            return prefix + "\n\n".join(results)
        context.areas.clear()
        context.filters.clear()
        fallback = _comfort(words, context) + " I'm listening if you'd like to say more."
        return await _listen(text, fallback, limit, self._model_transport)
