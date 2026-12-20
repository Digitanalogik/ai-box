# DeepSeek Harness wrapper (M3.4). Offline build, as for Pi, OpenCode and Goose.
# Stage two archives in the VM build context, as described in ../README.md:
# the official Node.js release, and the dsh npm tree packed on the host
# without running package scripts. Release tag dsh-v0.3.0-rc.4 is upstream
# commit 22a53e17f6b4c38096bfa655da76c46f2f9887b3. The npm packages carry no
# commit reference, so their sources were compared with that tag.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a numeric release or rc.
ARG DEEPSEEK_VERSION
RUN echo "${DEEPSEEK_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?$' || { echo "DEEPSEEK_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY node-v24.24.0-linux-x64.tar.gz dsh-0.3.0-rc.4-linux-x64.tar.gz /tmp/
# The entrypoint is a root-owned 0555 regular shim, not npm's symlink. Node
# is not on PATH: dsh starts its helpers through the running executable.
RUN set -eux; \
    test "$DEEPSEEK_VERSION" = "0.3.0-rc.4"; \
    echo "dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937  /tmp/node-v24.24.0-linux-x64.tar.gz" | sha256sum -c -; \
    echo "8332cd0a3b6907aa82379e5a52b8a3b3aa20f6f457f891ddca798fe34ddf9c15  /tmp/dsh-0.3.0-rc.4-linux-x64.tar.gz" | sha256sum -c -; \
    mkdir /opt/node /opt/dsh; \
    tar --no-same-owner --strip-components=1 -xzf /tmp/node-v24.24.0-linux-x64.tar.gz -C /opt/node; \
    tar --no-same-owner -xzf /tmp/dsh-0.3.0-rc.4-linux-x64.tar.gz -C /opt/dsh; \
    printf '#!/bin/sh\nexec /opt/node/bin/node /opt/dsh/lib/node_modules/@deepseek-ai/dsh/lib/bin.js "$@"\n' > /usr/local/bin/dsh; \
    chown root:root /usr/local/bin/dsh; \
    chmod 0555 /usr/local/bin/dsh; \
    rm /tmp/node-v24.24.0-linux-x64.tar.gz /tmp/dsh-0.3.0-rc.4-linux-x64.tar.gz; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root deepseek/run.sh deepseek/sandbox.cordis.yml /opt/sandbox/harnesses/deepseek/
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/deepseek/run.sh \
    && chmod 0444 /opt/sandbox/harnesses/deepseek/sandbox.cordis.yml

# The DEEPSEEK_* names are the registry's generic switches, which dsh does
# not read. dsh reads the DSH_* names. A workspace .env cannot set DSH_*.
# A dsh dependency copies its prebuilt native addon to /tmp and loads it
# from there. /tmp is noexec in the sandbox, so the cache is turned off and
# the addon loads from the read-only image.
ENV DO_NOT_TRACK=1 \
    DEEPSEEK_TELEMETRY_DISABLED=1 \
    DEEPSEEK_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    DSH_TELEMETRY_DISABLED=1 \
    DSH_TELEMETRY_MODE=DISABLED \
    DSH_PERMISSION_MODE=danger-full-access \
    NARB_DISABLE_NATIVE_CACHE=1

WORKDIR /workspace
USER 10001:10001
RUN test "$(dsh --version)" = "$DEEPSEEK_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/deepseek/run.sh"]
CMD []
