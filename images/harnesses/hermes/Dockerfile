# Hermes harness wrapper (M3.1). Derives from the hardened non-root base
# (D10, D18, D52). Runs unchanged against /v1/chat/completions (JSON + SSE);
# self-update and direct web-fetch tools stay disabled. Tier-1 validates this
# contract statically; live builds happen in Wave 2B (I10).
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed when the pin is missing.
ARG HERMES_VERSION
RUN test -n "${HERMES_VERSION}" || { echo "HERMES_VERSION build arg is required (D18 pin)" >&2; exit 1; }

USER root
RUN set -eux; \
    python3 -m pip install --no-cache-dir --disable-pip-version-check \
        "hermes-agent==${HERMES_VERSION}"; \
    rm -rf /root/.cache /tmp/*
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root hermes/run.sh /opt/sandbox/harnesses/hermes/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/hermes/run.sh

ENV DO_NOT_TRACK=1 \
    HERMES_TELEMETRY_DISABLED=1 \
    HERMES_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/hermes/run.sh"]
CMD []