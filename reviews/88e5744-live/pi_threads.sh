#!/bin/sh
# VM root: Pi's own thread count and whether it starts under RLIMIT_NPROC, runsc vs runc, with the hardening
# flags of run_held_container. Pi runs without network, so its provider call fails; threads are sampled live.
img=agent-sandbox/harness-pi:dev
probe='/opt/pi/pi -p "hello" >/dev/null 2>&1 & p=$!; m=0
for s in 0.3 0.7 1.5 3; do sleep $s; t=$(sed -n "s/^Threads:[[:space:]]*//p" /proc/$p/status 2>/dev/null); [ -n "$t" ] && [ "$t" -gt "$m" ] && m=$t; done
a=$(kill -0 $p 2>/dev/null && echo yes || echo no); kill $p 2>/dev/null; wait $p; echo "threads_max=$m alive_at_5.5s=$a rc=$?"'
for rt in runsc runc; do
  for lim in none 32 16 8; do
    set -- --rm --runtime=$rt --network none --ipc=none --user 10001:10001 --cap-drop=ALL \
           --security-opt=no-new-privileges:true --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=64m \
           --pids-limit 128 --memory 512m --cpus 2 -e HOME=/tmp --entrypoint sh
    [ "$lim" = none ] || set -- "$@" --ulimit nproc=$lim:$lim
    echo "$rt nproc=$lim -> $(timeout 60 docker run "$@" $img -c "$probe" 2>&1 | tail -1 | cut -c1-160)"
  done
done
