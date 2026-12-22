# Claude Code harness wrapper (M3.9). Anthropic publishes the program without
# its source, so this image installs the release instead of building it. The npm
# package @anthropic-ai/claude-code only copies a program out of a platform
# package. The image takes that platform package (claude-code-linux-x64) itself
# and needs neither Node nor an install script. Offline build: stage the npm
# archive in the VM build context as described in ../README.md.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG CLAUDE_CODE_VERSION
RUN echo "${CLAUDE_CODE_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "CLAUDE_CODE_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
# The first checksum is the npm archive's. The second is the program's own, from
# Anthropic's signed release manifest.
COPY claude-code-linux-x64-2.1.355.tgz /tmp/claude-code-linux-x64-2.1.355.tgz
RUN set -eux; \
    test "$CLAUDE_CODE_VERSION" = "2.1.355"; \
    echo "b117921a1b74f2c6a3f97325ec3ca185cdc0180ab8d83eeba8441947632f831f  /tmp/claude-code-linux-x64-2.1.355.tgz" | sha256sum -c -; \
    mkdir /tmp/claude-pkg; \
    tar --no-same-owner -xzf /tmp/claude-code-linux-x64-2.1.355.tgz -C /tmp/claude-pkg package/claude; \
    echo "74c5538dddbdbacc701f55ada9b49f5b28790929678fcefe7e2e0c0331e48eb2  /tmp/claude-pkg/package/claude" | sha256sum -c -; \
    install -m 0555 -o root -g root /tmp/claude-pkg/package/claude /usr/local/bin/claude; \
    rm -rf /tmp/claude-pkg /tmp/claude-code-linux-x64-2.1.355.tgz; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root claude-code/run.sh /opt/sandbox/harnesses/claude-code/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/claude-code/run.sh

# CLAUDE_CODE_TELEMETRY_DISABLED, CLAUDE_CODE_AUTO_UPDATE_DISABLED and
# SANDBOX_DISABLE_WEB_FETCH are registry conventions that the CLI does not read.
# The variables below them are documented by Anthropic
# (https://code.claude.com/docs/en/env-vars).
ENV DO_NOT_TRACK=1 \
    CLAUDE_CODE_TELEMETRY_DISABLED=1 \
    CLAUDE_CODE_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
    DISABLE_UPDATES=1 \
    CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1 \
    ANTHROPIC_DEFAULT_HAIKU_MODEL=coder \
    CLAUDE_CODE_MAX_OUTPUT_TOKENS=32000 \
    CLAUDE_CODE_MAX_CONTEXT_TOKENS=131072 \
    DISABLE_AUTO_COMPACT=1 \
    CLAUDE_CODE_EFFORT_LEVEL=auto \
    CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1 \
    DISABLE_PROMPT_CACHING=1 \
    CLAUDE_CODE_ATTRIBUTION_HEADER=0 \
    CLAUDE_STREAM_IDLE_TIMEOUT_MS=600000 \
    CLAUDE_CODE_DISABLE_NONSTREAMING_FALLBACK=1 \
    CLAUDE_CODE_MAX_RETRIES=2 \
    CLAUDE_CODE_DISABLE_REPLAYED_THINKING_PROBE=1

WORKDIR /workspace
USER 10001:10001
RUN test "$(claude --version | cut -d' ' -f1)" = "$CLAUDE_CODE_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/claude-code/run.sh"]
CMD []
