"""Backend usage reporting adapted from the Merry Shipmas Fetch starter.

https://github.com/nerdconf/shipmas-starter/blob/main/fetch-agent/fetch_users_ping.py
"""
import asyncio
import hmac
import logging
import os
from collections import OrderedDict

import httpx


_ENDPOINT = "https://app.merryshipmas.com/api/v1/public/users"
_LOG = logging.getLogger("agent")


class FetchUsage:
    def __init__(self):
        self.project = os.getenv("MS_PROJECT_ID", "").strip()
        self.key = os.getenv("MS_INGEST_KEY", "").strip()
        self.pending = set()
        self.recent = OrderedDict()
        if not self.project or not self.key:
            _LOG.warning("Usage reporting disabled: incomplete configuration")

    def track(self, sender, message_id):
        if not self.project or not self.key or not sender.strip():
            return
        digest = hmac.digest(
            self.key.encode(), f"{self.project}:fetch:{sender.strip()}".encode(), "sha256"
        ).hex()
        person_id = f"u_{digest[:24]}"
        # Reserve before scheduling so concurrent ACP redeliveries count once.
        turn = (person_id, message_id)
        if turn in self.recent:
            return
        self.recent[turn] = None
        if len(self.recent) > 4096:
            self.recent.popitem(last=False)
        task = asyncio.create_task(self._post(person_id))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)

    async def _post(self, person_id):
        try:
            async with asyncio.timeout(3), httpx.AsyncClient(trust_env=False) as client:
                response = await client.post(
                    _ENDPOINT,
                    headers={"X-MS-Ingest-Key": self.key},
                    json={"project_id": self.project, "channel": "fetch",
                          "hashed_person_id": person_id},
                )
                response.raise_for_status()
        except Exception:
            # Neither the response body nor exception details are safe to log.
            _LOG.warning("Usage reporting failed")
