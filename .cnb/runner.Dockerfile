# Custom CNB build runner image for ascend-docker
# Built and cached automatically per architecture by CNB via `docker.build`.
FROM cnbcool/default-build-env

RUN set -eux; \
    if command -v apt-get >/dev/null 2>&1; then \
      apt-get update -qq && \
      DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends -qq \
        python3 python3-pip jq curl wget git xz-utils tar gzip bzip2 unzip && \
      rm -rf /var/lib/apt/lists/*; \
    elif command -v apk >/dev/null 2>&1; then \
      apk add --no-cache python3 py3-pip jq bash curl wget git xz tar gzip bzip2 unzip; \
    elif command -v dnf >/dev/null 2>&1; then \
      dnf install -y -q python3 python3-pip jq curl wget git xz tar gzip bzip2 unzip && dnf clean all; \
    fi; \
    (python3 -m pip install --no-cache-dir --break-system-packages -q -i https://mirrors.huaweicloud.com/repository/pypi/simple uv wheel \
      || python3 -m pip install --no-cache-dir -q -i https://mirrors.huaweicloud.com/repository/pypi/simple uv wheel); \
    python3 --version && jq --version && uv --version && python3 -m wheel version
