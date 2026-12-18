#!/bin/sh
for c in $(docker ps -aq --no-trunc --filter label=sandbox.managed=true); do
  /usr/local/bin/runsc --root=/run/docker/runtime-runc/moby debug --ps "$c" 2>&1 | grep -vE "^ *$" | head -15
  docker inspect -f 'state={{.State.Status}} exit={{.State.ExitCode}}' "$c"
done
date -u +%T
