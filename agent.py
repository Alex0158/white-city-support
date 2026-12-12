"""White City Support ACP entry point. Only --live starts a Mailbox receiver."""
import argparse
import asyncio
import logging
import math
import os
from time import monotonic
from urllib.parse import quote
from uuid import UUID

from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)
from uagents_core.types import DeliveryStatus


def connection_test(name):
    return f"Hi, I'm {name}. This is a connection test. Support is not live yet."


async def deliver(ctx, sender, message, deadline):
    remaining = deadline - monotonic()
    try:
        if remaining > 0:
            async with asyncio.timeout(remaining):
                status = await ctx.send(sender, message, timeout=math.ceil(remaining))
            if status.status != DeliveryStatus.FAILED:
                return status.status.value
    except Exception:
        # SDK error details may contain the destination or private content.
        pass
    logging.getLogger("agent").warning("Could not confirm %s delivery", type(message).__name__)
    return "unconfirmed"


def chat_protocol(*, stub, name, verified_sessions=False, report_usage=False):
    from uagents import Protocol

    protocol = Protocol(spec=chat_protocol_spec)
    # Opt-in, five-minute local check. Never print message IDs, senders or content.
    measure_until = monotonic() + 300 if os.getenv("CHECK_ACK_TIMING") == "1" else 0
    if not stub:
        from conversation import Conversation
        from fetch_users_ping import FetchUsage

        conversation = Conversation()
        usage = FetchUsage() if report_usage else None

    @protocol.on_message(ChatMessage)
    async def on_message(ctx, sender, msg):
        received = monotonic()
        deadline = received + 15
        ack = ChatAcknowledgement(acknowledged_msg_id=msg.msg_id)
        sending = monotonic()
        delivery = await deliver(ctx, sender, ack, received + 3)
        if received < measure_until:
            try:
                print(f"ACP matched={ack.acknowledged_msg_id == msg.msg_id} "
                      f"start_ms={(sending - received) * 1000:.2f} "
                      f"end_ms={(monotonic() - received) * 1000:.2f} status={delivery}", flush=True)
            except OSError:
                pass  # A disconnected local observer must not interrupt the response.
        session = getattr(ctx, "session", None) if verified_sessions else None
        if not isinstance(session, UUID) or not session.int:
            session = None
        if not stub and session and any(
            isinstance(part, (StartSessionContent, EndSessionContent)) for part in msg.content
        ):
            conversation.end(sender, session)
        text = "\n".join(
            part.text.strip() for part in msg.content if isinstance(part, TextContent)
        ).strip()
        if not text:
            return
        if stub:
            result = connection_test(name)
        else:
            if usage:
                usage.track(sender, msg.msg_id)
            closing = any(isinstance(part, EndSessionContent) for part in msg.content)
            # Allow the conversation to return partial results before the outer
            # guard fires. Keep the final second for the response transport.
            try:
                async with asyncio.timeout(deadline - 1 - monotonic()):
                    result = await conversation.reply(
                        text, sender=sender, session=None if closing else session,
                        deadline=deadline - 2,
                    )
            except Exception:
                result = "I'm sorry, I couldn't finish your request. Please try again shortly."
            if session is None:
                result += "\n\nI can only use details from this message."
        await deliver(ctx, sender, ChatMessage(content=[TextContent(text=result)]), deadline)

    @protocol.on_message(ChatAcknowledgement)
    async def on_ack(ctx, sender, msg):
        pass

    return protocol


def require_seed():
    seed = os.environ.get("AGENT_SEED", "").strip()
    if not seed or seed.startswith("replace-with-") or seed == "shipmas-dev-seed-change-me":
        raise SystemExit("Set a private, unique AGENT_SEED in the environment first.")
    return seed


def run_mailbox(name, *, inspector, stub, verified_sessions, report_usage=False):
    seed = require_seed()
    from uagents import Agent, Model, asgi
    from uagents.registration import AlmanacApiRegistrationPolicy

    # The SDK otherwise listens on all interfaces and logs raw sender IDs on errors.
    asgi.HOST = "127.0.0.1"
    port = 8001
    agent = Agent(
        name=name, seed=seed, port=port, mailbox=True,
        handle=os.environ.get("AGENT_HANDLE") or None,
        description=("Connection test only. White City Support is in development. "
                     "Please use fictional examples only. No support or emergency service is live."
                     if stub else
                     "A listening ear, rated community support and live theatre listings near "
                     "White City, London. English demo. Use fictional examples only. "
                     "When enabled, planning and listening send the current message to "
                     "the ASI:One model. No clinical or emergency care."),
        registration_policy=AlmanacApiRegistrationPolicy(),  # No ledger transactions
        handle_messages_concurrently=True,
        enable_agent_inspector=inspector, store_message_history=False,
        report_events=False, log_level=logging.CRITICAL + 1,
    )
    # uAgents 0.26.1 starts Mailbox polling in the background. A REST route
    # keeps the loopback server running when Inspector is disabled.
    class Health(Model):
        ok: bool

    @agent.on_rest_get("/health", Health)
    async def health(ctx):
        return Health(ok=True)

    protocol = chat_protocol(stub=stub, name=name, verified_sessions=verified_sessions,
                             report_usage=report_usage)
    logging.getLogger("agent").setLevel(logging.WARNING)
    agent.include(protocol, publish_manifest=True)
    print(f"Starting Mailbox for {agent.address}", flush=True)
    if inspector:
        uri = quote(f"http://127.0.0.1:{port}")
        print(f"{agent.agentverse.url}/inspect/?uri={uri}&address={agent.address}", flush=True)
    agent.run()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="Start Mailbox and publish the ACP manifest")
    mode.add_argument("--address", action="store_true", help="Print only the derived public address")
    mode.add_argument("--local-test", metavar="TEXT",
                      help="One turn without Mailbox. Uses public sites and any enabled model.")
    parser.add_argument("--stub", action="store_true", help="Fixed connection test without lookups")
    parser.add_argument("--inspector", action="store_true", help="Enable local setup and in-memory inspection")
    parser.add_argument("--verified-sessions", action="store_true",
                        help="Reuse context only after verifying ASI:One session isolation")
    parser.add_argument("--report-usage", action="store_true",
                        help="Report live usage with MS_PROJECT_ID and MS_INGEST_KEY")
    args = parser.parse_args()
    if args.inspector and not (args.live and args.stub):
        parser.error("--inspector requires --live --stub")
    if args.report_usage and (not args.live or args.stub):
        parser.error("--report-usage requires --live without --stub")

    if args.address:
        from uagents_core.identity import Identity

        print(Identity.from_seed(require_seed(), 0).address)
        return

    name = os.environ.get("AGENT_NAME", "").strip() or "White City Support"
    if args.live:
        run_mailbox(name, inspector=args.inspector, stub=args.stub,
                    verified_sessions=args.verified_sessions, report_usage=args.report_usage)
        return
    if not args.local_test.strip():
        return
    if args.stub:
        print(connection_test(name))
    else:
        from conversation import Conversation

        print(asyncio.run(Conversation().reply(args.local_test)))


if __name__ == "__main__":
    main()
