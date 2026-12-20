# Stage both upstream archives in the isolated build context (see ../README.md).
FROM agent-sandbox/base:dev

ARG QWEN_CODE_VERSION
RUN echo "${QWEN_CODE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "QWEN_CODE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY node-v24.24.0-linux-x64.tar.gz qwen-code-0.30.6.tgz /tmp/
# The npm package bundles its required dependencies. Install only the Node
# executable and the bundle, with no package manager or install scripts.
# The shell parser triggered a Wasm compilation memory spike under runsc.
# Keep V8 on its baseline Wasm compiler within the common 512 MiB limit.
RUN set -eux; \
    test "$QWEN_CODE_VERSION" = "0.30.6"; \
    echo "dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937  /tmp/node-v24.24.0-linux-x64.tar.gz" | sha256sum -c -; \
    echo "cac81bc88cb8b262ae89eca119a332c28dd4e83870998294c4578dc1061f5a66  /tmp/qwen-code-0.30.6.tgz" | sha256sum -c -; \
    mkdir /opt/qwen-code; \
    tar --no-same-owner --strip-components=2 -xzf /tmp/node-v24.24.0-linux-x64.tar.gz -C /opt/qwen-code node-v24.24.0-linux-x64/bin/node; \
    tar --no-same-owner --strip-components=1 -xzf /tmp/qwen-code-0.30.6.tgz -C /opt/qwen-code; \
    printf '%s\n' '#!/bin/sh' 'exec /opt/qwen-code/node --liftoff-only /opt/qwen-code/cli-entry.js "$@"' > /usr/local/bin/qwen; \
    chmod 0555 /usr/local/bin/qwen; \
    rm /tmp/node-v24.24.0-linux-x64.tar.gz /tmp/qwen-code-0.30.6.tgz; \
    find /opt/qwen-code -perm /6000 -type f -exec chmod a-s {} +
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root qwen-code/run.sh /opt/sandbox/harnesses/qwen-code/run.sh
COPY --chown=root:root qwen-code/settings.json /etc/qwen-code/settings.json
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/qwen-code/run.sh

ENV DO_NOT_TRACK=1 \
    QWEN_CODE_TELEMETRY_DISABLED=1 \
    QWEN_CODE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    QWEN_TELEMETRY_ENABLED=false \
    QWEN_USAGE_STATISTICS_ENABLED=false \
    QWEN_CODE_DISABLE_PRECONNECT=1 \
    QWEN_CODE_DISABLE_ARTIFACT=1 \
    QWEN_DISABLE_AUTO_TITLE=1

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/qwen-code/run.sh"]
CMD []
