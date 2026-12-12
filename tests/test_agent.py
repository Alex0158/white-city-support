"""Offline ACP exercises using real protocol messages and a recording transport."""
import asyncio
import json
import logging
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
)
from uagents_core.models import Model
from uagents_core.types import DeliveryStatus, MsgStatus

from agent import chat_protocol


class RecordingContext:
    def __init__(self):
        self.session = uuid4()
        self.sent = []

    async def send(self, destination, message, timeout=30):
        self.sent.append((destination, message))
        return MsgStatus(
            status=DeliveryStatus.DELIVERED, detail="", destination=destination,
            endpoint="", session=self.session,
        )


async def receive(protocol, ctx, message, sender="fictional"):
    handler = protocol.signed_message_handlers[Model.build_schema_digest(message)]
    await handler(ctx, sender, message)


class ChatTests(unittest.IsolatedAsyncioTestCase):
    @patch.dict("os.environ", CHECK_ACK_TIMING="1", ENABLE_ASI_COMFORT="1",
                ASI_ONE_API_KEY="dummy", MS_PROJECT_ID="demo", MS_INGEST_KEY="dummy")
    async def test_private_story_stays_out_of_search_metrics_and_diagnostics(self):
        from tests.test_events import Clock, DETAILS, SCHEDULE, SHOW, VENUE, performance
        from tests.test_support import support_pages

        pages = {**support_pages(), SHOW: DETAILS, SCHEDULE: VENUE + performance()}
        marker, sender = "story-canary", "sender-canary"
        requests = []

        async def capture(request):
            requests.append(request)
            if request.url.host == "api.asi1.ai":
                return httpx.Response(503, text=marker)
            if request.method == "POST":
                return httpx.Response(200)
            return httpx.Response(200, text=pages[str(request.url)])

        protocol = chat_protocol(stub=False, name="Demo", report_usage=True)
        ctx = RecordingContext()
        with (
            patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=capture),
            patch("events.datetime", Clock),
            patch("builtins.print") as diagnostics,
            patch.object(logging.Logger, "handle") as logs,
        ):
            for prompt in ("Just listen.", "Find rated support and a play in White City."):
                msg = ChatMessage(content=[TextContent(text=f"I feel lonely. {marker} {prompt}")])
                await receive(protocol, ctx, msg, sender)
                self.assertEqual(ctx.sent[-2][1].acknowledged_msg_id, msg.msg_id)
            await asyncio.sleep(0)

        self.assertIn("listening", ctx.sent[1][1].text())
        self.assertIn("Parkview", ctx.sent[-1][1].text())
        self.assertIn("Cinderella", ctx.sent[-1][1].text())
        self.assertCountEqual([str(r.url) for r in requests if r.method == "GET"], pages)
        self.assertEqual(len(requests), len(pages) + 3)
        self.assertEqual(diagnostics.call_count, 2)
        for call in diagnostics.call_args_list:
            self.assertIn("ACP matched=True", call.args[0])
            self.assertIn("status=delivered", call.args[0])
        outputs = [entry.args[0].getMessage() for entry in logs.call_args_list]
        outputs.append(str(diagnostics.call_args_list))
        for request in requests:
            outputs.extend([str(request.url), str(request.headers)])
            if request.url.host == "api.asi1.ai":
                self.assertIn(marker, request.content.decode())
                self.assertNotIn(sender, request.content.decode())
            else:
                outputs.append(request.content.decode())
        for private in (marker, sender, str(msg.msg_id)):
            self.assertNotIn(private, " ".join(outputs))

    @patch.dict("os.environ", ENABLE_ASI_COMFORT="0",
                MS_PROJECT_ID="fictional-project", MS_INGEST_KEY="dummy")
    async def test_redelivery_acknowledged_twice_reports_one_pseudonymous_turn(self):
        protocol = chat_protocol(stub=False, name="Demo", report_usage=True)
        ctx = RecordingContext()
        message = ChatMessage(content=[TextContent(text="I feel lonely in White City. Just listen.")])
        requests = []

        async def capture(request):
            requests.append(request)
            return httpx.Response(200)

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=capture):
            await receive(protocol, ctx, message)
            await receive(protocol, ctx, message)
            await asyncio.sleep(0)  # Let the background requests reach the offline receiver.

        acks = [m.acknowledged_msg_id for _, m in ctx.sent if isinstance(m, ChatAcknowledgement)]
        self.assertEqual(acks, [message.msg_id, message.msg_id])
        request, = requests
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.headers["X-MS-Ingest-Key"], "dummy")
        self.assertEqual(json.loads(request.content), {
            "project_id": "fictional-project", "channel": "fetch",
            # Independent OpenSSL HMAC vector for fictional-project:fetch:fictional.
            "hashed_person_id": "u_e307c1ae88b7f7b21b7f5977",
        })

    async def test_hello_acknowledges_original_before_named_development_reply(self):
        protocol = chat_protocol(stub=True, name="Demo")
        self.assertTrue(protocol.verify())
        ctx = RecordingContext()
        hello = ChatMessage(content=[TextContent(text="Hello")])
        await receive(protocol, ctx, hello)
        (first, ack), (second, reply) = ctx.sent
        self.assertEqual((first, second), ("fictional", "fictional"))
        self.assertIsInstance(ack, ChatAcknowledgement)
        self.assertEqual(ack.acknowledged_msg_id, hello.msg_id)
        self.assertIsInstance(reply, ChatMessage)
        self.assertIn("Demo", reply.text())
        self.assertIn("not live", reply.text())

    async def test_only_acknowledges_controls_and_whitespace(self):
        protocol = chat_protocol(stub=True, name="Demo")
        ctx = RecordingContext()
        for part in (StartSessionContent(), TextContent(text="  "), EndSessionContent()):
            incoming = ChatMessage(content=[part])
            await receive(protocol, ctx, incoming)
            self.assertEqual(ctx.sent[-1][1].acknowledged_msg_id, incoming.msg_id)
        await receive(protocol, ctx, ChatAcknowledgement(acknowledged_msg_id=uuid4()))
        self.assertEqual(len(ctx.sent), 3)

    @patch.dict("os.environ", ENABLE_ASI_COMFORT="0")
    async def test_only_verified_session_continues_until_end(self):
        job = ChatMessage(content=[StartSessionContent(), TextContent(text="I didn't get the job.")])
        follow = ChatMessage(content=[TextContent(text="I'm still replaying it.")])
        for trusted in (False, True):
            protocol = chat_protocol(stub=False, name="Demo", verified_sessions=trusted)
            ctx = RecordingContext()
            await receive(protocol, ctx, job)
            self.assertIn("job", ctx.sent[-1][1].text())
            await receive(protocol, ctx, follow)
            self.assertEqual("job" in ctx.sent[-1][1].text(), trusted)
            await receive(protocol, ctx, ChatMessage(content=[EndSessionContent()]))
            await receive(protocol, ctx, follow)
            self.assertNotIn("job", ctx.sent[-1][1].text())

    async def test_failed_delivery_is_reported_without_raw_details(self):
        class OfflineContext(RecordingContext):
            async def send(self, destination, message, timeout=30):
                status = await super().send(destination, message, timeout)
                if isinstance(message, ChatMessage):
                    status.status = DeliveryStatus.FAILED
                    status.detail = "private-canary"
                return status

        ctx = OfflineContext()
        with self.assertLogs("agent", level="WARNING") as logs:
            await receive(chat_protocol(stub=True, name="Demo"), ctx,
                          ChatMessage(content=[TextContent(text="Hello")]))
        self.assertNotIn("private-canary", str(logs.output))
        self.assertNotIn("fictional", str(logs.output))

    @patch.dict("os.environ", ENABLE_ASI_COMFORT="1", ASI_ONE_API_KEY="simulated")
    async def test_slow_upstream_does_not_delay_another_ack_or_urgent_reply(self):
        protocol = chat_protocol(stub=False, name="Demo")
        slow, urgent = RecordingContext(), RecordingContext()
        waiting, release = asyncio.Event(), asyncio.Event()

        async def stalled(request):
            waiting.set()
            await release.wait()
            raise RuntimeError("private-canary")

        with patch.object(httpx.AsyncHTTPTransport, "handle_async_request", side_effect=stalled):
            question = ChatMessage(content=[TextContent(text="I feel lonely.")])
            task = asyncio.create_task(receive(protocol, slow, question))
            await asyncio.wait_for(waiting.wait(), 1)
            self.assertEqual(slow.sent[0][1].acknowledged_msg_id, question.msg_id)
            danger = ChatMessage(content=[TextContent(text="I'm in immediate danger in England.")])
            await asyncio.wait_for(receive(protocol, urgent, danger, sender="second"), 1)
            self.assertEqual(urgent.sent[0][1].acknowledged_msg_id, danger.msg_id)
            self.assertIn("999", urgent.sent[1][1].text())
            release.set()
            await task
            self.assertNotIn("private-canary", slow.sent[1][1].text())


class MailboxTests(unittest.TestCase):
    @patch.dict("os.environ", {"AGENT_SEED": "fictional"}, clear=True)
    @patch("sys.argv", ["agent.py", "--live"])
    def test_product_mailbox_uses_local_binding_and_describes_the_demo(self):
        from agent import main
        from uagents import asgi

        # Capture SDK configuration without starting a receiver or publishing anything.
        with patch("uagents.Agent") as receiver, patch.object(asgi, "HOST", "0.0.0.0"):
            receiver.return_value.address = "fictional"
            main()
            settings = receiver.call_args.kwargs
            self.assertEqual(asgi.HOST, "127.0.0.1")
            self.assertFalse(settings["enable_agent_inspector"])
            self.assertFalse(settings["report_events"])
            self.assertFalse(settings["store_message_history"])
            for detail in ("support", "fictional"):
                self.assertIn(detail, settings["description"].lower())

    @patch.dict("os.environ", {"AGENT_SEED": "fictional"}, clear=True)
    @patch("sys.argv", ["agent.py", "--live"])
    def test_mailbox_stays_available_without_inspector(self):
        from agent import main
        from uagents import asgi

        probes = []

        async def serve_in_memory(server):
            transport = httpx.ASGITransport(app=server.config.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
                health = await client.get("/health")
                history = await client.get("/messages")
                probes.append((server.config.host, health.status_code, health.json(), history.status_code))

        # Use the real SDK lifecycle with no network, publication or port binding.
        asyncio.set_event_loop(asyncio.new_event_loop())
        self.addCleanup(asyncio.set_event_loop, None)
        with (
            patch.object(asgi, "HOST", "0.0.0.0"),
            patch("socket.socket.connect", side_effect=OSError),
            patch("socket.getaddrinfo", side_effect=OSError),
            patch("uagents.Agent.publish_manifest"),
            patch("uagents.Agent.start_registration_loop"),
            patch("uagents.agent.update_agent_status"),
            patch("aiohttp.ClientSession.get", side_effect=OSError),
            patch("uvicorn.Server.serve", serve_in_memory),
        ):
            main()
        self.assertEqual(probes, [("127.0.0.1", 200, {"ok": True}, 404)])
