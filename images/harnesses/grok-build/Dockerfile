# Grok Build CLI harness wrapper, formerly Cursor CLI (ADR-0011). The 2.x client is published without its source, so this
# image installs the pinned official Linux x64 binary offline. Stage it in the VM build context as described in ../README.md.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG GROK_BUILD_VERSION
RUN echo "${GROK_BUILD_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "GROK_BUILD_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY agent-host-2.0.25-linux-x86_64 /tmp/agent-host-2.0.25-linux-x86_64
RUN set -eux; \
    test "$GROK_BUILD_VERSION" = "2.0.25"; \
    echo "beab55874d800d0c12946f349f2508e83c64cf4773c03f377611dafcf30e6f6f  /tmp/agent-host-2.0.25-linux-x86_64" | sha256sum -c -; \
    install -m 0555 -o root -g root /tmp/agent-host-2.0.25-linux-x86_64 /usr/local/bin/grok; \
    rm /tmp/agent-host-2.0.25-linux-x86_64; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
# The client unpacks 385 MB at its first start, more than /tmp holds, and runs programs from there. Unpack it here instead,
# as the agent's user (every agent-host command unpacks first), and check every file against the vendor's list. The client
# compares file times to the nanosecond and image layers keep whole seconds, so set whole seconds in the files and in its
# own list of times, .unpacked.
ENV GROK_AGENT_HOST_RUNTIME_DIR=/opt/grok-runtime
RUN set -eu; umask 022; install -d -o 10001 -g 10001 /opt/grok-runtime /tmp/unpack; \
    HOME=/tmp/unpack GROK_HOME=/tmp/unpack/.grok setpriv --reuid=10001 --regid=10001 --clear-groups grok agent-host --help >/dev/null; \
    rm -rf /tmp/unpack; chown -R root:root /opt/grok-runtime; \
    cd /opt/grok-runtime/[0-9a-f]*/; rm -rf node-compile-cache; sha256sum --quiet -c SHA256SUMS; \
    find . -type f -exec touch -d @1767225600 {} +; \
    awk '{ $2 = "1767225600000000000"; print }' .unpacked > /tmp/times; cat /tmp/times > .unpacked; rm /tmp/times; \
    touch -d @1767225600 .unpacked; chmod -R a+rX,go-w /opt/grok-runtime
COPY --chown=root:root grok-build/requirements.toml /etc/grok/requirements.toml
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root grok-build/run.sh /opt/sandbox/harnesses/grok-build/run.sh
RUN chmod 0444 /etc/grok/requirements.toml && chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/grok-build/run.sh

# One worker thread for each pool: the client starts several programs that each have some. The two allocator settings, for
# glibc (Node) and jemalloc (the main program), save about 100 MiB. Without them the kernel ends the client at 512 MiB (ADR-0013).
ENV DO_NOT_TRACK=1 \
    GROK_BUILD_TELEMETRY_DISABLED=1 \
    GROK_BUILD_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    UV_THREADPOOL_SIZE=1 \
    TOKIO_WORKER_THREADS=1 \
    MALLOC_ARENA_MAX=1 \
    MALLOC_CONF=narenas:1,dirty_decay_ms:0,muzzy_decay_ms:0

WORKDIR /workspace
USER 10001:10001
RUN grok --version | grep -q "^grok $GROK_BUILD_VERSION "
ENTRYPOINT ["/opt/sandbox/harnesses/grok-build/run.sh"]
CMD []
