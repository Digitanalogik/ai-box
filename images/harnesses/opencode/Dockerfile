# Stage the pinned Linux x64 archive in the offline VM build context.
FROM agent-sandbox/base:dev

ARG OPENCODE_VERSION
RUN echo "${OPENCODE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "OPENCODE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
COPY opencode-linux-x64.tar.gz /tmp/opencode-linux-x64.tar.gz
RUN set -eux; \
    test "$OPENCODE_VERSION" = "2.6.4"; \
    echo "df2551f1e95cb7f2a2582643303693faf09d0cda16689d5f9f7b1ff380bdd170  /tmp/opencode-linux-x64.tar.gz" | sha256sum -c -; \
    tar --no-same-owner -xzf /tmp/opencode-linux-x64.tar.gz -C /usr/local/bin opencode; \
    chmod 0555 /usr/local/bin/opencode; \
    rm /tmp/opencode-linux-x64.tar.gz
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root opencode/run.sh opencode/opencode.json /opt/sandbox/harnesses/opencode/
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/opencode/run.sh

ENV DO_NOT_TRACK=1 \
    OPENCODE_TELEMETRY_DISABLED=1 \
    OPENCODE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    OPENCODE_CONFIG=/opt/sandbox/harnesses/opencode/opencode.json \
    OPENCODE_DISABLE_MODELS_FETCH=1 \
    OPENCODE_DISABLE_AUTOUPDATE=1 \
    OPENCODE_DISABLE_PROJECT_CONFIG=1 \
    OPENCODE_DISABLE_CLAUDE_CODE=1 \
    OPENCODE_DISABLE_FILEWATCHER=1 \
    OPENCODE_DISABLE_FFF=1 \
    OPENCODE_DISABLE_FREE_MODELS=1

WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["/opt/sandbox/harnesses/opencode/run.sh"]
CMD []
