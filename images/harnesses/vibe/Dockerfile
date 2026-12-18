# Offline pip build (M3.18). Stage the pinned wheelhouse in the VM build
# context as described in images/harnesses/README.md. mistral-vibe needs a
# GIL Python 3.12 or newer; the base image provides CPython 3.12.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG VIBE_VERSION
RUN echo "${VIBE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "VIBE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY mistral-vibe-wheels.tar.gz /tmp/mistral-vibe-wheels.tar.gz
RUN set -eux; \
    test "$VIBE_VERSION" = "3.2.7"; \
    echo "6295f5e8ff00bd86294c892984b3fc02f397a0b838b53af409b2117a9c2bd225  /tmp/mistral-vibe-wheels.tar.gz" | sha256sum -c -; \
    mkdir -p /tmp/vibe-wheels; \
    tar --no-same-owner -xzf /tmp/mistral-vibe-wheels.tar.gz -C /tmp/vibe-wheels; \
    python3 -m pip install --no-cache-dir --disable-pip-version-check \
        --no-index --find-links=/tmp/vibe-wheels \
        "mistral-vibe==${VIBE_VERSION}"; \
    rm -rf /root/.cache /tmp/vibe-wheels /tmp/mistral-vibe-wheels.tar.gz
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root vibe/run.sh /opt/sandbox/harnesses/vibe/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/vibe/run.sh

ENV DO_NOT_TRACK=1 \
    VIBE_TELEMETRY_DISABLED=1 \
    VIBE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1

WORKDIR /workspace
USER 10001:10001
RUN test "$(vibe --version)" = "vibe $VIBE_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/vibe/run.sh"]
CMD []
