#!/bin/sh
# Describe a leftover sandbox container: state, processes inside, bounded PID 1, gateway reachability.
for c in $(docker ps -aq --no-trunc --filter label=sandbox.managed=true); do
  docker inspect -f 'state={{.State.Status}} paused={{.State.Paused}} started={{.State.StartedAt}} task={{index .Config.Labels "sandbox.task_id"}}' "$c"
  echo "pid1: $(docker inspect -f '{{join .Args " "}}' "$c" | cut -c1-80)"
  /usr/local/bin/runsc --root=/run/docker/runtime-runc/moby ps "$c" 2>&1 | head -12
  /usr/local/bin/runsc --root=/run/docker/runtime-runc/moby trace list "$c" 2>&1 | head -4
  echo "networks: $(docker inspect -f '{{range $k, $v := .NetworkSettings.Networks}}{{$k}} {{end}}' "$c")"
done
echo "gateway or relay processes: $(ps -eo args | grep -cE 'm2_d1_spike|tools/m2_d1_spike' | tr -d ' ')"
ls -d /root/p21/out/benchmark/lr-q4-abort-01 2>&1 | head -2
