# Stage the pinned Linux x64 archive in the offline VM build context.
FROM agent-sandbox/base:dev

ARG GOOSE_VERSION
RUN echo "${GOOSE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "GOOSE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY goose-x86_64-unknown-linux-musl.tar.gz /tmp/goose-x86_64-unknown-linux-musl.tar.gz
RUN set -eux; \
    test "$GOOSE_VERSION" = "1.64.0"; \
    echo "b5e60faa5ba4a90d146ecd2dd49d10a4d87155a0ef87bf12e0069ddae095e5f2  /tmp/goose-x86_64-unknown-linux-musl.tar.gz" | sha256sum -c -; \
    tar --no-same-owner -xzf /tmp/goose-x86_64-unknown-linux-musl.tar.gz -C /usr/local/bin ./goose; \
    chmod 0555 /usr/local/bin/goose; \
    rm /tmp/goose-x86_64-unknown-linux-musl.tar.gz
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root goose/run.sh goose/task.json /opt/sandbox/harnesses/goose/
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/goose/run.sh

ENV DO_NOT_TRACK=1 \
    GOOSE_TELEMETRY_DISABLED=1 \
    GOOSE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    GOOSE_TELEMETRY_ENABLED=false \
    GOOSE_DISABLE_SESSION_NAMING=true \
    GOOSE_DISABLE_KEYRING=1 \
    GOOSE_MODE=auto \
    GOOSE_CONTEXT_LIMIT=262144 \
    GOOSE_AUTO_COMPACT_THRESHOLD=0 \
    GOOSE_MAX_TOKENS=64000 \
    GOOSE_MAX_TURNS=1000

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/goose/run.sh"]
CMD []
