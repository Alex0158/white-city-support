#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || { [ "$1" != "--check" ] && [ "$1" != "--live" ]; }; then
    echo "Usage: sh worker.sh --check | --live" >&2
    exit 2
fi

if [ "${AGENT_HANDLE:-}" != "whitecitysupport" ]; then
    echo "White City Support handle mismatch" >&2
    exit 1
fi

address=$(python -B agent.py --address)
if [ "$address" != "agent1q27tf0g5anxz56rrc5l2qvnu5fk00s0jkt7hrf6p0pv7dnrhm4gw5td8quf" ]; then
    echo "White City Support address mismatch" >&2
    exit 1
fi

if [ "$1" = "--live" ]; then
    exec python -B agent.py --live
fi
echo "White City Support identity verified locally"
