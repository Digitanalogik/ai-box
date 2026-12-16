# Offline Linux x64 build. Stage the official release in the VM build
# context as described in docs/fi/QUICKSTART-LIVE.md section 5.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG PI_VERSION
RUN echo "${PI_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "PI_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY pi-linux-x64.tar.gz /tmp/pi-linux-x64.tar.gz
RUN set -eux; \
    test "$PI_VERSION" = "1.10.0"; \
    echo "9d3ab63c88f9974b74526b206592f50b2ef6e5858a5016d174a0234b28a6bd82  /tmp/pi-linux-x64.tar.gz" | sha256sum -c -; \
    tar --no-same-owner -xzf /tmp/pi-linux-x64.tar.gz -C /opt; \
    printf '%s\n' '#!/bin/sh' 'exec /opt/pi/pi "$@"' > /usr/local/bin/pi; \
    chmod 0555 /usr/local/bin/pi; \
    rm /tmp/pi-linux-x64.tar.gz
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root pi/run.sh /opt/sandbox/harnesses/pi/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/pi/run.sh

ENV DO_NOT_TRACK=1 \
    PI_OFFLINE=1 \
    PI_TELEMETRY_DISABLED=1 \
    PI_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1

WORKDIR /workspace
USER 10001:10001
RUN test "$(pi --version)" = "$PI_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/pi/run.sh"]
CMD []
