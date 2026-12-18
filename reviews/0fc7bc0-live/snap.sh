#!/bin/sh
# Guest-side view after a host interruption: relay processes, sandboxes, containers.
ps -eo pid,etimes,args | grep -E "m2_d1_spike|docker exec|runsc-sandbox|timeout [0-9]+" | grep -v grep | cut -c1-120
echo "containers=$(docker ps -aq --filter label=sandbox.managed=true | wc -l)"
echo "sandboxes=$(/usr/local/bin/runsc --root=/run/docker/runtime-runc/moby list 2>/dev/null | tail -n +2 | wc -l)"
