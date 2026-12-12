# White City Support · Mailbox handover

Proposed for one operator on Railway Hobby. Local preparation only. The
[existing profile](https://agentverse.ai/agents/details/agent1q27tf0g5anxz56rrc5l2qvnu5fk00s0jkt7hrf6p0pv7dnrhm4gw5td8quf/profile)
and [@whitecitysupport](https://asi1.ai/ai/whitecitysupport) must stay paired.
Keep one receiver across all machines and environments.

## Before any upload or change

- Obtain approval for provider, workspace, region, billing limit and duration,
  code upload, secret storage, Mailbox handover, test messages and rollback.
  Keep CI disabled throughout 12 December 2026. Use no GitHub integration,
  preview deployments or automatic updates.
- [Hobby](https://docs.railway.com/pricing/plans) costs US$5 per month including
  $5 usage, with excess billed separately. For example, average 0.25 GB RAM
  and 0.05 vCPU for a month plus 1 GB outbound would use $3.55 of that credit.
  Actual usage is unmeasured. Check workspace usage and limits before cutover
  and daily through judging. A hard spending limit can interrupt service.
  Model usage needs separate approval.
- Record the local release, launch settings and process supervisor. Keep that
  release and its private environment available for recovery. In the approved
  environment with the original AGENT_SEED and AGENT_HANDLE=whitecitysupport,
  run `sh worker.sh --check`. This only compares the derived address and
  configured handle with the expected pair. Independently check the profile,
  Mailbox connection and handle routing. Stop on any mismatch.
- Use a dedicated private service. Limit access to trusted operators. Supply
  the original AGENT_SEED as a [sealed variable](https://docs.railway.com/variables).
  Builds and running code can access sealed values. Review the release and
  dependencies before granting access. Never upload local settings, logs,
  storage or the working directory. Use a reviewed clean export of the
  approved commit containing only runtime Python modules, requirements.txt
  and worker.sh. Keep secrets out of commands, build output and history.
- Leave optional features off. For separately approved V2 planning, first
  disclose current-turn model processing and confirm API charges and data
  handling, then set ENABLE_ASI_PLANNING=1 and seal ASI_ONE_API_KEY.
  Leave ENABLE_ASI_COMFORT=0. Keep Inspector, usage reporting, timing
  diagnostics and cross-turn context disabled for this handover.

## Switch and verify

1. Prepare one [Railpack Python](https://railpack.com/languages/python) service
   with RAILPACK_PYTHON_VERSION=3.12, AGENT_HANDLE=whitecitysupport, one
   region and one replica. Disable [Serverless](https://docs.railway.com/deployments/serverless).
   Choose [Always](https://docs.railway.com/deployments/restart-policy) for
   restarts. Free and Trial lack that policy. No domain, public port, volume,
   cron or platform HTTP probe is needed. Do not start a deployment yet.
2. Disable local auto-restart, stop the identified local receiver and confirm
   its process and loopback listener have stopped. Check for other workers
   and pending deployments. Only then manually deploy with start command
   `sh worker.sh --live`. This checks identity again before publishing the
   protocol and polling. It cannot detect another machine using the seed.
3. Confirm a single active deployment, the expected public startup address
   and no restart loop. Inside the container check for HTTP 200 and
   `{"ok":true}` with
   `python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8001/health", timeout=3).read())'`.
   This checks only the local server. Railway [healthchecks](https://docs.railway.com/deployments/healthchecks)
   cannot reach loopback and do not provide ongoing monitoring.
4. With the Mac receiver still off, use the original short link from an
   authorised ordinary account. Send “I missed out on a job. Please just
   listen.” and “Find rated human support in White City and how to reach
   them.” Expect one relevant reply each, verify the current rating and
   contact against source pages, and time Send to visible completion
   (under 20 seconds). Record UTC time, release, deployment, public identity,
   replica count, timing and pass/fail only. Exclude chat and sender data.
5. Repeat after a controlled restart with the same release and settings.
   Avoid rolling deployments, which can overlap even with one replica.
   For replacements, [stop the old deployment](https://docs.railway.com/deployments/deployment-actions)
   and verify zero active or pending workers before launching the next one.
   Allow a short interruption. Recheck after changes and daily through judging.

## Recovery

Abort pending deployments and use Railway's Remove deployment action to stop
the active worker. A process kill alone can cause an automatic restart.
Confirm no running, queued or restarting cloud receiver before restoring the
known local release, original secret environment and supervisor. Repeat the
identity, loopback and two conversation checks. If cloud shutdown is uncertain,
keep local polling off and resolve that uncertainty first.
