# Codex CLI harness wrapper (M3.1). Derives from the hardened non-root base
# (D10, D18, D52). Node.js + npm come from the pinned Debian Bookworm archive
# inside the isolated build run; Stage 2 must lock the base by immutable
# @sha256 digest and verify the Codex pin (D53). Telemetry and auto-update
# stay disabled. Tier-1 validates statically; live builds happen in Wave 2B
# (I10). Codex may target /v1/responses (registry: requires_responses_api).
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned Codex release at build time
# (D18); the build fails closed when the pin is missing.
ARG CODEX_VERSION
RUN test -n "${CODEX_VERSION}" || { echo "CODEX_VERSION build arg is required (D18 pin)" >&2; exit 1; }

USER root
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends nodejs npm; \
    npm install -g --ignore-scripts "@openai/codex@${CODEX_VERSION}"; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/* /root/.cache /tmp/*
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root codex/run.sh /opt/sandbox/harnesses/codex/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/codex/run.sh

ENV DO_NOT_TRACK=1 \
    CODEX_TELEMETRY_DISABLED=1 \
    CODEX_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/codex/run.sh"]
CMD []