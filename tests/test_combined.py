"""Fictional dual requests through the conversation and ACP boundaries."""
import asyncio
from time import monotonic
import unittest
from unittest.mock import patch

import httpx

from agent import chat_protocol
from conversation import Conversation
from tests.test_agent import ChatMessage, RecordingContext, TextContent, receive
from tests.test_events import Clock, DETAILS, SCHEDULE, SHOW, VENUE, VUE, performance
from tests.test_support import CQC, SERVICE, support_pages


class CombinedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.pages = {**support_pages(), SHOW: DETAILS, SCHEDULE: VENUE + performance()}
        self.urls = []

        async def respond(transport, request):
            self.urls.append(str(request.url))
            return httpx.Response(200, text=self.pages[str(request.url)])

        self.enterContext(patch.object(httpx.AsyncHTTPTransport, "handle_async_request", respond))
        self.enterContext(patch("events.datetime", Clock))
        self.chat = Conversation()

    async def ask(self, text):
        return await self.chat.reply(text, sender="fictional", session="one")

    async def test_both_results_with_sources_after_acknowledging_distress(self):
        result = await self.ask("I feel low. Private-canary. Find rated support and a play in White City.")
        self.assertLess(result.index("low"), result.index("Parkview"))
        for fact in (SERVICE, CQC, "Cinderella", SCHEDULE, "18:00"):
            self.assertIn(fact, result)
        self.assertCountEqual(self.urls, self.pages)

    async def test_event_budget_does_not_require_known_support_fees(self):
        result = await self.ask("Find rated support and a play for up to £17 in White City.")
        self.assertIn(SERVICE, result)
        self.assertIn("From £17", result)

    async def test_natural_outings_keep_the_budget_and_acknowledge_a_rough_week(self):
        for question in ("Could you find somewhere to go", "Where can I go", "What can I do"):
            with self.subTest(question=question):
                self.urls.clear()
                result = await self.ask(
                    f"It’s been a rough week. {question} near White City tonight for £25 or less?"
                )
                self.assertCountEqual(self.urls, [SHOW, SCHEDULE])
                self.assertLess(result.index("week"), result.index("Cinderella"))
                self.assertIn("From £17", result)
        result = await self.ask("Where can I go near White City tonight for £15 or less?")
        self.assertNotIn("book-online", result)
        self.assertIn("No match", result)

    @patch.dict("os.environ", ENABLE_ASI_COMFORT="0")
    async def test_outing_language_without_an_outing_request(self):
        await self.ask("Find somewhere to go near White City tonight.")
        self.urls.clear()
        for message in ("Actually, I don’t want to go anywhere. Can you just listen?",
                        "What can I do about feeling lonely?",
                        "Where can I go for human support near White City?"):
            answer = await self.ask(message)
            self.assertNotIn("Cinderella", answer)
            self.assertNotIn(SCHEDULE, self.urls)
        self.assertIn(SERVICE, answer)

    async def test_each_request_uses_its_own_area(self):
        result = await self.ask("Find counselling near my home in Guildford and a show in White City.")
        self.assertIn("covers", result)
        self.assertIn("https://www.nhs.uk/", result)
        self.assertIn("Cinderella", result)
        self.assertCountEqual(self.urls, [SCHEDULE, SHOW])

    async def test_changing_the_price_preserves_time_and_day_limits(self):
        self.pages[SCHEDULE] = VENUE + performance() + performance(13, "20:00")
        await self.ask("Find rated support and a play after 7pm only for tonight in White City.")
        result = await self.ask("What about a play up to £25?")
        self.assertIn("No match", result)
        self.assertNotIn("book-online", result)

    async def test_screening_followup_stays_with_the_cinema(self):
        self.pages[VUE] = "<title>Vue Westfield Cinema</title>"
        await self.ask("Find rated support and screenings in White City tonight.")
        result = await self.ask("What about £15?")
        self.assertIn(VUE, result)
        self.assertNotIn("Cinderella", result)

    async def test_followup_preserves_the_support_area_separately(self):
        await self.ask("Find rated support in Guildford and a show in White City.")
        self.urls.clear()
        result = await self.ask("What about rated support for free?")
        self.assertIn("covers", result)
        self.assertFalse(self.urls)

    async def test_ack_then_parallel_lookups_preserve_the_play_when_cqc_stalls(self):
        protocol = chat_protocol(stub=False, name="Demo")
        ctx = RecordingContext()
        message = ChatMessage(content=[TextContent(text="Find rated support and a play in White City.")])
        checking_rating = asyncio.Event()
        checking_schedule = asyncio.Event()

        async def slow_rating(transport, request):
            if str(request.url) == CQC:
                checking_rating.set()
                await asyncio.Event().wait()
            if str(request.url) == SCHEDULE:
                checking_schedule.set()
            return httpx.Response(200, text=self.pages[str(request.url)])

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", slow_rating):
            started = monotonic()
            task = asyncio.create_task(receive(protocol, ctx, message))
            async with asyncio.timeout(1):
                await checking_rating.wait()
                await checking_schedule.wait()
            self.assertEqual(ctx.sent[0][1].acknowledged_msg_id, message.msg_id)
            await task
            self.assertLessEqual(monotonic() - started, 15)
        self.assertEqual(len(ctx.sent), 2)
        result = ctx.sent[1][1].text()
        self.assertIn("couldn't verify", result)
        self.assertIn("https://www.nhs.uk/", result)
        self.assertIn("Cinderella", result)
        self.assertIn(SCHEDULE, result)

    async def test_missing_home_area_does_not_block_white_city_plan(self):
        result = await self.ask("Find rated support near my home and a play in White City.")
        self.assertIn("postcode", result)
        self.assertIn("Cinderella", result)
        self.assertCountEqual(self.urls, [SHOW, SCHEDULE])

    async def test_ongoing_attack_takes_priority_over_all_lookups(self):
        for text in ("Someone is attacking me right now.",
                     "I’m being attacked right now in England. Find rated support and a play in White City."):
            with self.subTest(text=text):
                answer = await self.ask(text)
                self.assertIn("999", answer)
                self.assertFalse(self.urls)

    async def test_declining_an_outing_does_not_trigger_a_search(self):
        for text in ("I don't want to go out tonight in White City. I just need someone to listen.",
                     "I do not want a movie tonight in White City.",
                     "Please don't find events in White City tonight.",
                     "I only need someone to listen. No activities tonight in White City."):
            with self.subTest(text=text):
                await self.ask("Find a play in White City.")
                self.urls.clear()
                answer = await self.ask(text)
                self.assertFalse(self.urls)
                self.assertIn("listening", answer)
