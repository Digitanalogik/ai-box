# Codex CLI harness wrapper (M3.7). Offline build: stage the pinned standalone
# Codex distribution in the VM build context as described in ../README.md. The
# release archive holds a single musl binary and nothing else, so no Node, npm
# or apt layer is needed at build or run time (review C2: the npm route could
# not resolve nodejs/npm under --network=none). Telemetry and auto-update stay
# disabled. Tier-1 validates statically; live builds happen in the preparation
# VM (I10). Codex targets /v1/responses only (registry: requires_responses_api).
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned Codex release at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG CODEX_VERSION
RUN echo "${CODEX_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "CODEX_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
# The standalone archive holds one static binary: install it as a root-owned
# 0555 regular file (WRP-4 — never a symlink the entrypoint could re-point) and
# re-strip SUID/SGID bits introduced by the layer (D52).
COPY codex-x86_64-unknown-linux-musl.tar.gz /tmp/codex-x86_64-unknown-linux-musl.tar.gz
# Codex skips dynamic PATH aliases for a temporary CODEX_HOME. Its Unix
# apply_patch entry point uses argv[0]. Install that alias in the read-only
# image and keep the launcher target a regular file.
RUN set -eux; \
    test "$CODEX_VERSION" = "0.179.0"; \
    echo "8b465d21c85547983e2b4c789f5c05075b746fcff7cd67455b65481c78c93e74  /tmp/codex-x86_64-unknown-linux-musl.tar.gz" | sha256sum -c -; \
    mkdir /tmp/codex-pkg; \
    tar --no-same-owner -xzf /tmp/codex-x86_64-unknown-linux-musl.tar.gz -C /tmp/codex-pkg codex-x86_64-unknown-linux-musl; \
    install -m 0555 -o root -g root /tmp/codex-pkg/codex-x86_64-unknown-linux-musl /usr/local/bin/codex; \
    ln -s /usr/local/bin/codex /usr/local/bin/apply_patch; \
    rm -rf /tmp/codex-pkg /tmp/codex-x86_64-unknown-linux-musl.tar.gz; \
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
# The attested non-root UID must be able to run the pinned binary, and it must
# report that pin (review C2: the npm route had no such check).
RUN test "$(codex --version 2>/dev/null | head -1 | cut -d' ' -f2-)" = "$CODEX_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/codex/run.sh"]
CMD []
