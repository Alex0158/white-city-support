"""Synthetic requests at the conversation boundary, with public HTTP simulated."""
import unittest
from datetime import datetime
from unittest.mock import patch

import httpx

from conversation import Conversation


class Clock(datetime):
    @classmethod
    def now(cls, tz):
        return cls(2026, 12, 12, 14, 30, tzinfo=tz)


SHOW = "https://lyric.co.uk/shows/cinderella-2026/"
SCHEDULE = SHOW + "book-now/"
VUE = "https://www.myvue.com/cinema/westfield/whats-on"
VENUE = """<title>Cinderella - Lyric</title>
<section class="site-footer__venue"><p>Lyric Hammersmith Theatre<br>
Lyric Square, King St,<br>London W6 0QL</p></section>"""
DETAILS = VENUE + """<div class="sidebar__content_details">
Restoration Levy A £2 per basket fee applies to all standard ticket purchases.</div>"""


def performance(day=12, start="18:00", price=15, status="last-few"):
    return f"""<li class="event-instance" data-instance-date="2026-12-{day}" data-instance-time="{start}">
    <div class="event-instance__bands desktop"><div class="event-instance__band">
    £{price} - £56 <div>+ £2 restoration levy</div></div></div>
    <cog-booking class="booking-button booking-button--{status}">
    <a data-booking-btn href="https://lyric.co.uk/book-online/123">Book now</a>
    <span aria-hidden="true" data-booking-status="sold-out">Sold out</span>
    </cog-booking></li>"""


class EventTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pages = {SHOW: DETAILS, SCHEDULE: VENUE + performance()}

        async def respond(transport, request):
            return httpx.Response(200, text=self.pages[str(request.url)])

        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", respond))
        self.chat = Conversation()
        self.enterContext(patch("events.datetime", Clock))

    async def ask(self, text):
        return await self.chat.reply(text, sender="fictional", session="one")

    async def test_feeling_low_and_asking_for_a_plan(self):
        result = await self.ask("I feel low. Find me something to do in White City tonight.")
        for detail in ("feeling so low", "Cinderella", "12 Dec 2026", "18:00", "Lyric Hammersmith",
                       "£17", "Last few", "https://lyric.co.uk/book-online/123", SCHEDULE):
            self.assertIn(detail, result)

    async def test_rechecks_published_price_on_budget_change(self):
        result = await self.ask("Find a show in Hammersmith tonight for two up to £32.")
        self.assertIn("From £32", result)
        self.pages[SCHEDULE] = VENUE + performance(price=20)
        self.assertIn("No match", await self.ask("What about £35?"))

    async def test_other_date_only_after_no_eligible_performance_tonight(self):
        self.pages[SCHEDULE] = (VENUE + performance(start="17:30") + performance(status="sold-out")
                                + performance(start="20:00", status="cancelled")
                                + performance(day=13, start="17:30", status="available"))
        result = await self.ask("Find a show near Shepherd’s Bush tonight.")
        self.assertIn("13 Dec 2026 at 17:30", result)
        self.assertIn("No match", await self.ask("Tonight only."))

    async def test_cinema_request_never_switches_to_theatre(self):
        self.pages[VUE] = "<title>Vue Westfield Cinema</title>"
        result = await self.ask("Find a movie in White City tonight.")
        self.assertIn(VUE, result)
        self.assertNotIn("Cinderella", result)

    async def test_an_explicit_earliest_time_overrides_the_evening_default(self):
        self.pages[SCHEDULE] = VENUE + performance(start="17:30") + performance()
        result = await self.ask("Find a show in White City tonight from 17:30.")
        self.assertIn("17:30", result)

    async def test_incomplete_listing_cannot_justify_a_different_date(self):
        self.pages[SCHEDULE] = VENUE + performance(start="") + performance(day=13)
        result = await self.ask("Find a show near White City tonight.")
        self.assertIn("couldn't verify", result)
        self.assertIn(SCHEDULE, result)
        self.assertNotIn("13 Dec", result)

    async def test_outside_area_does_not_get_a_white_city_plan(self):
        result = await self.ask("Find a show in Guildford tonight.")
        self.assertIn("White City", result)
        self.assertNotIn("Cinderella", result)

    async def test_low_energy_plan_keeps_it_to_one_stop(self):
        result = await self.ask("I'm exhausted. Find me something to do near White City tonight.")
        self.assertIn("straight home", result)

    async def test_unsupported_event_type_never_becomes_a_play(self):
        for kind in ("jazz event", "concert", "comedy show"):
            with self.subTest(kind=kind):
                result = await self.ask(f"Find a {kind} in White City tonight for under 10 pounds.")
                self.assertNotIn("Cinderella", result)
                self.assertIn(kind.split()[0], result)
                self.assertIn("can't verify", result)

    async def test_budget_formats_apply_to_the_whole_party_and_followups(self):
        for budget in ("10 pounds", "10 GBP", "GBP 10", "£10", "10"):
            with self.subTest(budget=budget):
                self.chat = Conversation()
                result = await self.ask(f"Find a play in White City tonight for under {budget}.")
                self.assertIn("No match", result)
                self.assertIn("From £17", await self.ask("17 pounds please."))
                self.assertIn("No match", await self.ask("For two please."))
                self.assertIn("From £32", await self.ask("GBP 32."))

    async def test_show_me_a_film_keeps_the_cinema_on_a_budget_change(self):
        self.pages[VUE] = "<title>Vue Westfield Cinema</title>"
        self.assertIn(VUE, await self.ask("Show me a film in White City tonight."))
        self.assertIn(VUE, await self.ask("What about £25?"))

    async def test_short_time_change_reads_the_new_schedule(self):
        self.assertIn("18:00", await self.ask("Find a play in White City tonight."))
        self.pages[SCHEDULE] = VENUE + performance() + performance(start="19:30")
        self.assertIn("19:30", await self.ask("After 7pm please."))
