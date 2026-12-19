# Cline CLI harness wrapper (M3.15). Offline build: stage the pinned npm
# platform tarball (@cline/cli-linux-x64) in the VM build context as
# described in ../README.md. The Bun-compiled binary is self-contained, so no
# Node or Bun runtime is needed at build or run time.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG CLINE_VERSION
RUN echo "${CLINE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "CLINE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY cline-linux-x64-3.0.77.tar.gz /tmp/cline-linux-x64-3.0.77.tar.gz
RUN set -eux; \
    test "$CLINE_VERSION" = "3.0.77"; \
    echo "6f9f6e3f7aae2b1a68a1fdfddcfa59c1326931e9ca8dfd80e8ef0cc7a60e43f2  /tmp/cline-linux-x64-3.0.77.tar.gz" | sha256sum -c -; \
    mkdir /tmp/cline-pkg; \
    tar --no-same-owner -xzf /tmp/cline-linux-x64-3.0.77.tar.gz -C /tmp/cline-pkg package/bin/cline; \
    install -m 0555 -o root -g root /tmp/cline-pkg/package/bin/cline /usr/local/bin/cline; \
    rm -rf /tmp/cline-pkg /tmp/cline-linux-x64-3.0.77.tar.gz; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root cline/run.sh /opt/sandbox/harnesses/cline/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/cline/run.sh

# The binary reads DO_NOT_TRACK and CLINE_TELEMETRY_DISABLED (verified in
# 3.0.77); CLINE_AUTO_UPDATE_DISABLED is the registry convention the CLI does
# not read, and auto-update is off via the per-run global settings. Workspace
# trust is required for the non-interactive run in /workspace; runtime file
# logging stays off. The per-run provider settings live under /tmp (run.sh).
ENV DO_NOT_TRACK=1 \
    CLINE_TELEMETRY_DISABLED=1 \
    CLINE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    CLINE_TRUST_WORKSPACE=1 \
    CLINE_LOG_ENABLED=0

WORKDIR /workspace
USER 10001:10001
RUN test "$(cline --version)" = "$CLINE_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/cline/run.sh"]
CMD []
