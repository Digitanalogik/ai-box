# Hardened non-root base image for isolated AI agent harnesses (M1.4c).
# Stage 1 dev build pins the Python 3.12 Debian Bookworm slim release; Stage 2
# production builds should additionally pin the immutable @sha256 digest (D53).
FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="agent-sandbox-base" \
      org.opencontainers.image.description="Hardened non-root base image and unarmed reference harness for The Invisible Box" \
      org.opencontainers.image.licenses="MIT"

ENV AWS_EC2_METADATA_DISABLED=true \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp/sandbox-home \
    TMPDIR=/tmp \
    XDG_CACHE_HOME=/tmp/sandbox-home/.cache \
    XDG_CONFIG_HOME=/tmp/sandbox-home/.config \
    GIT_CONFIG_NOSYSTEM=1 \
    GIT_CONFIG_GLOBAL=/tmp/sandbox-home/.gitconfig

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends git; \
    python3 -m pip install --no-cache-dir --disable-pip-version-check "pytest==8.3.5"; \
    rm -f /bin/su /usr/bin/su; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +; \
    groupadd --gid 10001 sandbox; \
    useradd --uid 10001 --gid 10001 --home-dir /tmp/sandbox-home --no-create-home --shell /bin/sh sandbox; \
    install -d -m 0755 -o root -g root /opt/sandbox; \
    install -d -m 0555 -o root -g root /input; \
    install -d -m 0755 -o 10001 -g 10001 /workspace; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* /root/.cache /tmp/*

COPY reference_harness.py /opt/sandbox/reference_harness.py
RUN chown root:root /opt/sandbox/reference_harness.py \
    && chmod 0555 /opt/sandbox/reference_harness.py

WORKDIR /workspace
USER 10001:10001

ENTRYPOINT ["python3", "-B", "/opt/sandbox/reference_harness.py"]
CMD []
