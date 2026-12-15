# AIMO-Orchestrator harness wrapper (M3.1). Derives from the hardened
# non-root base (D10, D18, D52). Tier-1 validates this contract statically;
# live image builds and container runs happen in Wave 2B (I10: no
# runtime_verified claim is made from Tier-1 tests).
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG AIMO_VERSION
RUN echo "${AIMO_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "AIMO_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
RUN set -eux; \
    python3 -m pip install --no-cache-dir --disable-pip-version-check \
        "aimo-orchestrator==${AIMO_VERSION}"; \
    rm -rf /root/.cache /tmp/*
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root aimo/run.sh /opt/sandbox/harnesses/aimo/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/aimo/run.sh

ENV DO_NOT_TRACK=1 \
    AIMO_TELEMETRY_DISABLED=1 \
    AIMO_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/aimo/run.sh"]
CMD []
