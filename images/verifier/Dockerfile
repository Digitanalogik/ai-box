# Clean networkless Independent Test Verifier container image (M1.4c / M3.1).
# Runs with --network none --read-only against frozen /workspace_ro:ro so agent
# stdout can never fabricate passing test results (I2, I8).
FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="agent-sandbox-verifier" \
      org.opencontainers.image.description="Networkless independent test verifier for frozen sandbox workspace snapshots" \
      org.opencontainers.image.licenses="MIT"

ENV AWS_EC2_METADATA_DISABLED=true \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp/verifier-home \
    TMPDIR=/tmp \
    XDG_CACHE_HOME=/tmp/verifier-home/.cache \
    XDG_CONFIG_HOME=/tmp/verifier-home/.config \
    SANDBOX_VERIFIER_NETWORKLESS=1

RUN set -eux; \
    python3 -m pip install --no-cache-dir --disable-pip-version-check "pytest==8.3.5"; \
    rm -f /bin/su /usr/bin/su; \
    find / -xdev -perm /6000 -type f -exec chmod a-s {} +; \
    groupadd --gid 10001 verifier; \
    useradd --uid 10001 --gid 10001 --home-dir /tmp/verifier-home --no-create-home --shell /bin/sh verifier; \
    install -d -m 0755 -o root -g root /opt/verifier; \
    install -d -m 0555 -o root -g root /workspace_ro; \
    rm -rf /root/.cache /tmp/*

COPY verify.py /opt/verifier/verify.py
RUN chown root:root /opt/verifier/verify.py \
    && chmod 0555 /opt/verifier/verify.py

WORKDIR /tmp
USER 10001:10001

ENTRYPOINT ["python3", "-B", "/opt/verifier/verify.py"]
CMD ["--workspace", "/workspace_ro"]
