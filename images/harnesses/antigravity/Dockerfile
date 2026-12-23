# Antigravity CLI harness wrapper (ADR-0010). Google publishes `agy` without
# its source, so this image installs the pinned official Linux x64 release
# archive offline, checking both the manifest SHA-512 and pinned SHA-256
# checksums of the archive and extracted binary. Stage the archive in the VM
# build context as described in ../README.md.
FROM agent-sandbox/base:dev

# Release owner supplies the reviewed, pinned harness version at build time
# (D18); the build fails closed unless the pin is a strict numeric version.
ARG ANTIGRAVITY_VERSION
RUN echo "${ANTIGRAVITY_VERSION}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || { echo "ANTIGRAVITY_VERSION must be a strict numeric version pin (D18)" >&2; exit 1; }

USER root
# First checksum: official manifest SHA-512 of the archive.
# Second checksum: pinned SHA-256 of the archive.
# Third checksum: pinned SHA-256 of the extracted `antigravity` ELF binary.
COPY antigravity-cli-linux-x64-1.6.2.tar.gz /tmp/antigravity-cli-linux-x64-1.6.2.tar.gz
RUN set -eux; \
    test "$ANTIGRAVITY_VERSION" = "1.6.2"; \
    echo "97ce6d696c04f8cc871a92097c043e0f9d092298963a7ec2af8d9b5f72d83dc2b62ebb067fbf2ab8d4d06bbabb91408504dbfd24f93f557fd39d40088cdae971  /tmp/antigravity-cli-linux-x64-1.6.2.tar.gz" | sha512sum -c -; \
    echo "5d27b2b25f8a142815bf412d9a0bbde5e0cba4839f04616e6032f142b190736a  /tmp/antigravity-cli-linux-x64-1.6.2.tar.gz" | sha256sum -c -; \
    mkdir /tmp/agy-pkg; \
    tar --no-same-owner -xzf /tmp/antigravity-cli-linux-x64-1.6.2.tar.gz -C /tmp/agy-pkg antigravity; \
    echo "d44ab3fb5911bb0d5cf11ec64b53c6bb5f53d2958b01431c99ab3c3750052fab  /tmp/agy-pkg/antigravity" | sha256sum -c -; \
    install -m 0555 -o root -g root /tmp/agy-pkg/antigravity /usr/local/bin/agy; \
    rm -rf /tmp/agy-pkg /tmp/antigravity-cli-linux-x64-1.6.2.tar.gz; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +
COPY --chown=root:root launcher.py /opt/sandbox/harnesses/launcher.py
COPY --chown=root:root antigravity/run.sh /opt/sandbox/harnesses/antigravity/run.sh
RUN chmod 0555 /opt/sandbox/harnesses/launcher.py /opt/sandbox/harnesses/antigravity/run.sh

# Registry conventions plus documented Antigravity CLI switches
# (https://antigravity.google/docs/cli/reference and cli/troubleshooting).
ENV DO_NOT_TRACK=1 \
    ANTIGRAVITY_TELEMETRY_DISABLED=1 \
    ANTIGRAVITY_AUTO_UPDATE_DISABLED=1 \
    SANDBOX_DISABLE_WEB_FETCH=1 \
    AGY_CLI_DISABLE_AUTO_UPDATE=true \
    AGY_CLI_GRAPHICS=off \
    AGY_CLI_OSC94=off \
    AGY_CLI_AUTO_COMPACT_OVERRIDE=198144

WORKDIR /workspace
USER 10001:10001
RUN test "$(agy --version | head -1)" = "$ANTIGRAVITY_VERSION"
ENTRYPOINT ["/opt/sandbox/harnesses/antigravity/run.sh"]
CMD []
