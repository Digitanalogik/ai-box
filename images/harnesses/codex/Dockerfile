# Codex CLI harness wrapper (M3.1). Derives from the hardened non-root base
# (D10, D18, D52). Node.js + npm come from the pinned Debian Bookworm archive
# inside the isolated build run; Stage 2 must lock the base by immutable
# @sha256 digest and verify the Codex pin (D53). Telemetry and auto-update
# stay disabled. Tier-1 validates statically; live builds happen in Wave 2B
# (I10). Codex may target /v1/responses (registry: requires_responses_api).
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned Codex release at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG CODEX_VERSION
RUN echo "${CODEX_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "CODEX_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
# npm -g installs a symlink; replace it with a root-owned 0555 regular shim
# (WRP-4) so the entrypoint cannot be re-pointed via a writable symlink, and
# re-strip SUID/SGID bits introduced by the apt layer (D52).
RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends nodejs npm; \
    npm install -g --ignore-scripts "@openai/codex@${CODEX_VERSION}"; \
    codex_target="$(readlink -f /usr/local/bin/codex)"; \
    rm -f /usr/local/bin/codex; \
    printf '#!/bin/sh\nexec node %s "$@"\n' "${codex_target}" > /usr/local/bin/codex; \
    chown root:root /usr/local/bin/codex; \
    chmod 0555 /usr/local/bin/codex; \
    rm -rf /root/.npm /var/lib/apt/lists/* /root/.cache /tmp/*; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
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
