"""Free, flexible activities with times and costs controlled locally."""
import asyncio
from datetime import datetime, timedelta
import json
import os
import re
from time import monotonic

import httpx

from events import LONDON


PLAN = (r"\b(plan|map out|put together|arrange|organise|organize|cheer me up|lift my mood|"
        r"(help|make) me feel better|what (can|should) i do today)\b")
HOME = r"\b(at home|stay(?:ing)? (?:at )?home|stay(?:ing)? in|indoors|don't want to go out)\b"


def _window(words):
    now = datetime.now(LONDON)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    start = now
    if re.search(r"\b(evening|tonight)\b", words):
        start = max(now, now.replace(hour=18, minute=0, second=0))
    if "afternoon" in words:
        start = max(now, now.replace(hour=12, minute=0, second=0))
    finish = None
    for prep, hour, minute, period in re.findall(
        r"\b(from|at|after|until|to|by|before)\s+(\d{1,2})(?::([0-5]\d))?\s*(am|pm)?\b", words
    ):
        h = int(hour)
        if h > 23 or (period and not 1 <= h <= 12):
            continue
        if period:
            h = h % 12 + (12 if period == "pm" else 0)
        when = now.replace(hour=h, minute=int(minute or 0), second=0, microsecond=0)
        if prep in {"from", "at", "after"}:
            start = max(now, when)
        else:
            finish = when
    if duration := re.search(r"\b(\d{1,3}|one|two|three|an?)\s*(hours?|hrs?|minutes?|mins?)\b", words):
        amount = int(duration[1]) if duration[1].isdigit() else {"two": 2, "three": 3}.get(duration[1], 1)
        finish = min(finish or midnight, start + timedelta(minutes=amount * (60 if duration[2][0] == "h" else 1)))
    if not finish:
        if "afternoon" in words:
            finish = min(start + timedelta(minutes=150), now.replace(hour=18, minute=0, second=0))
        elif re.search(r"\b(my day|rest of (?:the day|today)|today)\b", words):
            finish = midnight
        else:
            finish = start + timedelta(minutes=150)
    return start, min(midnight, finish)


def free_plan(words, *, activity="music", energy="normal"):
    start, end = _window(words)
    if end <= start:
        return "That time has passed in London. For now, take a quiet moment to rest (£0)."
    steps = [
        "Get comfortable and relax your shoulders to ease into the next few minutes.",
        ACTIVITIES[activity],
        "Name one small comfort you noticed today to wind down.",
    ]
    if energy == "low" or re.search(r"\b(low energy|no energy|exhausted|tired|drained|worn out)\b", words):
        steps = steps[:2]
    if end - start < timedelta(minutes=3):
        steps = steps[:1]
    place = "At home" if re.search(HOME, words) else "Wherever you are"
    until = end.strftime("%H:%M") if start.date() == end.date() else "midnight"
    lines = [f"{place} · London time · {start:%H:%M} to {until}. Take breaks between steps."]
    for index, action in enumerate(steps):
        when = start + (end - start) * index / len(steps)
        lines.append(f"{when:%H:%M} · {action} (£0)")
    return "\n".join([*lines, "Easier option: just get comfortable and rest."])


ACTIVITIES = {
    "music": "Pick a familiar song or hum it to give your thoughts a gentle focus.",
    "draw": "Draw a nearby object with a fingertip to shift your attention to its shape.",
    "write": "Compose a two-line story in your head to let your imagination wander.",
    "move": "Gently stretch your hands if comfortable to break up sitting time.",
}


def _tool(name, description, properties):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": list(properties), "additionalProperties": False},
    }}


TOOLS = [
    _tool("plan", "Choose a free, solo activity for a general day plan or time at home.", {
        "activity": {"type": "string", "enum": list(ACTIVITIES)},
        "energy": {"type": "string", "enum": ["low", "normal"]},
    }),
    _tool("find_events", "Check real local activities or events for an outing.", {}),
    _tool("find_support", "Check human support services and ratings when requested.", {}),
]


async def choose_tools(text, deadline, transport=None):
    key = os.getenv("ASI_ONE_API_KEY")
    remaining = min(5, deadline - monotonic())
    if os.getenv("ENABLE_ASI_PLANNING") != "1" or not key or remaining <= 0:
        return {}
    prompt = ("Choose all applicable tools in one turn. For a plan without a location or "
              "at home use plan only. For a local outing use find_events. Also use "
              "find_support if asked for human services. For listening only use no tools.")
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
                ], "tools": TOOLS, "parallel_tool_calls": True},
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            if choice["finish_reason"] != "tool_calls":
                return {}
            selected = {}
            for call in choice["message"]["tool_calls"]:
                function = call["function"]
                name = function["name"]
                args = json.loads(function["arguments"])
                if call["type"] != "function" or name in selected:
                    return {}
                if name == "plan":
                    if (set(args) != {"activity", "energy"} or args["activity"] not in ACTIVITIES
                            or args["energy"] not in ("low", "normal")):
                        return {}
                elif name not in ("find_events", "find_support") or args != {}:
                    return {}
                selected[name] = args
            return selected
    except (TimeoutError, httpx.HTTPError, ValueError, LookupError, TypeError, AttributeError):
        return {}
