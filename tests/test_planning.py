"""Fictional planning requests with a frozen London clock and HTTP fixtures."""
import unittest
from unittest.mock import patch

from conversation import Conversation
from tests.test_events import Clock


class PlanTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", ENABLE_ASI_COMFORT="0", ENABLE_ASI_PLANNING="0"))
        self.enterContext(patch("planning.datetime", Clock, create=True))
        self.chat = Conversation()

    async def test_free_rest_of_today_without_location(self):
        answer = await self.chat.reply("Plan my day")
        self.assertIn("14:30", answer)
        self.assertIn("midnight", answer)
        self.assertEqual(answer.count("£0"), 3)
        self.assertIn("Easier", answer)
        self.assertNotIn("postcode", answer)

    async def test_home_evening_energy_and_explicit_window(self):
        for prompt, start, end, count in (
            ("Plan a quiet evening at home", "18:00", "20:30", 3),
            ("I feel sad and exhausted. Plan my day at home for 30 minutes", "14:30", "15:00", 2),
            ("Help me feel better", "14:30", "17:00", 3),
            ("Plan my evening from 7pm to 8:30pm at home", "19:00", "20:30", 3),
        ):
            with self.subTest(prompt=prompt):
                answer = await self.chat.reply(prompt)
                self.assertIn(f"{start} to {end}", answer)
                self.assertEqual(answer.count("£0"), count)
                if "home" in prompt:
                    self.assertIn("home", answer)
                if "sad" in prompt:
                    self.assertLess(answer.index("sorry"), answer.index(start))

    @patch.dict("os.environ", ENABLE_ASI_PLANNING="1", ASI_ONE_API_KEY="dummy")
    async def test_native_activity_choice_without_lookups_or_history(self):
        import json
        import httpx
        payloads = []

        def model(request):
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls",
                "message": {"tool_calls": [{"type": "function", "function": {
                    "name": "plan", "arguments": '{"activity":"draw","energy":"low"}'
                }}]}}]})

        chat = Conversation(model_transport=httpx.MockTransport(model))
        for text in ("Please just listen.", "I'm in danger. Plan my day."):
            self.assertNotIn("£0", await chat.reply(text, sender="private", session="one"))
        message = "Plan a quiet evening at home. I love sketching."
        answer = await chat.reply(message, sender="private", session="one")
        self.assertIn("Draw", answer)
        self.assertEqual(answer.count("£0"), 2)
        payload, = payloads
        self.assertEqual(payload["messages"][1:], [{"role": "user", "content": message}])
        self.assertNotIn("private", str(payload))
        self.assertNotIn("web_search_options", payload)

    @patch.dict("os.environ", ENABLE_ASI_PLANNING="1", ASI_ONE_API_KEY="dummy")
    async def test_outing_with_local_area_uses_selected_lookup_only(self):
        import httpx
        from tests.test_events import SHOW, DETAILS, SCHEDULE, VENUE, performance
        pages = {SHOW: DETAILS, SCHEDULE: VENUE + performance()}
        urls = []

        async def fetch(transport, request):
            urls.append(str(request.url))
            return httpx.Response(200, text=pages[str(request.url)])

        def model(request):
            return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls",
                "message": {"tool_calls": [{"type": "function", "function": {
                    "name": "find_events", "arguments": "{}"
                }}]}}]})

        chat = Conversation(model_transport=httpx.MockTransport(model))
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", fetch), patch("events.datetime", Clock):
            answer = await chat.reply("Plan my evening in White City.")
            self.assertIn("Cinderella", answer)
            home = await chat.reply("Plan my evening at home in White City.")
            self.assertIn("At home", home)
        self.assertCountEqual(urls, pages)

    @patch.dict("os.environ", ENABLE_ASI_PLANNING="1", ASI_ONE_API_KEY="dummy")
    async def test_no_tools_for_cancellation_and_timeout_preserves_free_plan(self):
        import httpx
        calls = []

        def stalled(request):
            calls.append(request)
            raise httpx.ReadTimeout("private-canary")

        chat = Conversation(model_transport=httpx.MockTransport(stalled))
        for prompt in ("Cancel the plan", "Forget my plan", "Stop planning", "Please just listen"):
            self.assertIn("listening", await chat.reply(prompt))
        self.assertFalse(calls)
        answer = await chat.reply("I had a bad day. Plan something to make me feel better.")
        self.assertIn("£0", answer)
        self.assertNotIn("private-canary", answer)
        self.assertEqual(len(calls), 1)

    @patch.dict("os.environ", ENABLE_ASI_PLANNING="1", ASI_ONE_API_KEY="dummy")
    async def test_model_can_recognise_two_requests_without_exact_keywords(self):
        import httpx
        from tests.test_events import SHOW, DETAILS, SCHEDULE, VENUE, performance
        from tests.test_support import support_pages
        pages = {SHOW: DETAILS, SCHEDULE: VENUE + performance(), **support_pages()}

        async def fetch(transport, request):
            return httpx.Response(200, text=pages[str(request.url)])

        def model(request):
            calls = [{"type": "function", "function": {"name": name, "arguments": "{}"}}
                     for name in ("find_support", "find_events")]
            return httpx.Response(200, json={"choices": [{"finish_reason": "tool_calls",
                "message": {"tool_calls": calls}}]})

        chat = Conversation(model_transport=httpx.MockTransport(model))
        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", fetch), patch("events.datetime", Clock):
            result = await chat.reply("Plan an outing in White City and find a real person to talk to.")
            self.assertIn("Parkview", result)
            self.assertIn("Cinderella", result)

    async def test_gentle_afternoon(self):
        answer = await self.chat.reply("Could you map out a gentle afternoon for me?")
        self.assertIn("14:30 to 17:00", answer)
