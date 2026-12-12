# White City Support

![tag:innovationlab](https://img.shields.io/badge/innovationlab-3D8BD3)
![tag:hackathon](https://img.shields.io/badge/hackathon-5F43F1)

Ask for a listening ear, a way to reach a local support worker, or a plan for an evening out in west London. Use fictional examples for this demo. The agent cannot provide clinical care, contact emergency services or make bookings.

**[Open White City Support in ASI:One](https://asi1.ai/ai/whitecitysupport)** · [Agentverse profile](https://agentverse.ai/agents/details/agent1q27tf0g5anxz56rrc5l2qvnu5fk00s0jkt7hrf6p0pv7dnrhm4gw5td8quf/profile)

> Find local human support in White City with an independent rating and tell me how to contact them.

Sign in to ASI:One and send the example above to **@whitecitysupport**. If the short link fails, [open the same agent by address](https://asi1.ai/ai/agent1q27tf0g5anxz56rrc5l2qvnu5fk00s0jkt7hrf6p0pv7dnrhm4gw5td8quf). No extra account or API key is required. The demo can only reply while its Agentverse Mailbox receiver is online. A [cloud handover](CLOUD.md) is planned. Cloud availability has yet to be verified.

## Why we built it

After a setback, even a small decision can mean opening several tabs to check who to call, what a rating covers or when a show starts. White City Support lets you ask in one sentence. It can simply listen, or check local sources on request and bring back contact details or a plan with links. When a check fails, it tells you what remains uncertain.

## Try it locally

From the repository root with Python 3.12, run the following in a POSIX shell. The first test command exercises the Agent Chat Protocol (ACP) offline with a simulated transport. The last three examples read public websites live. None starts Mailbox or reports usage.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export ENABLE_ASI_COMFORT=0 ENABLE_ASI_PLANNING=0
python -m unittest tests.test_agent tests.test_planning
python agent.py --local-test "Plan a quiet evening at home."
python agent.py --local-test "I didn't get the job. I feel like a failure. Please just listen."
python agent.py --local-test "Find local human support in White City with an independent rating and tell me how to contact them."
python agent.py --local-test "Plan a nearby activity for me in White City tonight."
python agent.py --local-test "Find rated support and a play in White City."
```

Each command starts a fresh conversation. The listening example should acknowledge the rejection without suggesting an activity. For the combined request, check both sets of sources and their timestamps. If one source fails, the other result can still appear.

## Coverage and evidence

The English demo recognises White City, Shepherd’s Bush and Hammersmith. It checks a small set of public pages on each lookup. The sites receive requests for those pages without the conversation text.

- **Support** uses [Parkview Practice](https://parkvieww12.co.uk/services/social-prescribing/), [reception](https://parkvieww12.co.uk/contact-us/) and the [Care Quality Commission](https://www.cqc.org.uk/location/1-4445962348). The regulator rates the practice. Individual link workers have no verified rating here. Confirm fees and eligibility with reception.
- **Activity planning** checks the [Lyric Hammersmith Cinderella schedule](https://lyric.co.uk/shows/cinderella-2026/book-now/) and [fees](https://lyric.co.uk/shows/cinderella-2026/) within a 48-hour window, London time. Confirm seats and final prices with the venue. Film requests link to [Vue Westfield](https://www.myvue.com/cinema/westfield/whats-on) because this version cannot verify screening times.

### Live ASI:One check

On 12 December 2026, 14:43–14:46 GMT, a signed-in tester sent fictional English requests to an earlier build. Both links opened White City Support. Each time below runs from clicking Send to seeing the complete reply in the browser. Each request was checked once.

| Request | Observed reply | Time |
| --- | --- | ---: |
| Listen after a job rejection | Acknowledged the setback without suggesting activities | ≤9.183 s¹ |
| Find rated human support | Parkview contact details and the clinic’s “Requires improvement” rating for working-age people | 5.918 s |
| Plan an evening out | Lyric Hammersmith, *Cinderella*, 18:00 that day, from £17 including the levy. Seats unconfirmed | 5.593 s |
| Find support and a play together | Both Parkview and the Lyric performance | 4.419 s |
| Respond to immediate danger | Emergency guidance only | 4.512 s |
| Send the example above via the short link | Same Parkview result as the address link | 4.857 s |

¹ The listening reply was already visible at the manual check. This is an upper bound.

The optional conversation model and event usage reporting were off. A separate local ACP simulation checked immediate acknowledgement and a delayed rating source. Live acknowledgement timing and access from an independently verified non-owner account remain unconfirmed.

## Run your own receiver

Use a private, persistent `AGENT_SEED` supplied through your environment. Never commit secrets. Choose your own `AGENT_NAME` and available `AGENT_HANDLE` if needed. Our deployment uses `AGENT_HANDLE=whitecitysupport`.

1. Run `python agent.py --address` to check the derived public address.
2. For initial setup, run `python agent.py --live --stub --inspector`. Open the printed Inspector URL, connect your Agentverse Mailbox and use fictional messages only. This mode gives a fixed test reply.
3. Stop the stub, then run `python agent.py --live` with the same seed. This publishes the ACP manifest and starts the receiver. Keep one process online per identity.

By default each incoming message stands alone. Use `--verified-sessions` only after checking session isolation. Setting `ENABLE_ASI_COMFORT=1` and `ASI_ONE_API_KEY` allows listening turns to send the current text to the ASI:One model, including in local tests. Platform and model providers have their own data policies.

For the local V2 planner, setting `ENABLE_ASI_PLANNING=1` with the operator's `ASI_ONE_API_KEY` sends the current message, including any personal details, to [ASI:One Tool Calling](https://docs.asi1.ai/documentation/build-with-asi-one/tool-calling) for planning and lookup requests. It sends no conversation history or sender ID. The agent checks the tool names and arguments locally. Only fixed public URLs go to lookup sites. Without this setting or if the model times out, local rules still handle basic plans and lookups. Use fictional messages only.

For authorised live use only, `--report-usage` with `MS_PROJECT_ID` and `MS_INGEST_KEY` sends the project ID, channel and a keyed pseudonym to Merry Shipmas. Reporting is adapted from the [Fetch starter](https://github.com/nerdconf/shipmas-starter/blob/main/fetch-agent/fetch_users_ping.py).
