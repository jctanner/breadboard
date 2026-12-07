# ── Stage 1: Build arch-query with embedded architecture data ────
FROM docker.io/library/golang:1.25-bookworm AS arch-query-builder

RUN apt-get update && apt-get install -y --no-install-recommends python3 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN git clone --depth 1 https://github.com/opendatahub-io/architecture-context.git && \
    cd architecture-context/src/arch-query && \
    GOTOOLCHAIN=auto make build-embedded && \
    cp ../../bin/arch-query /build/arch-query


# ── Stage 2: Build OpenCode from its source repository ──────────
FROM docker.io/oven/bun:1.3.14-debian AS opencode-builder

# Pin the integration source: upstream dev no longer has packages/opencode.
ARG OPENCODE_REPO=https://github.com/jctanner/opencode.git
ARG OPENCODE_REF=9f55fe01b9304cc34534dbf1e69b0f8c4bfc8c77

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates python3 make g++ && rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN git init . \
    && git remote add origin "${OPENCODE_REPO}" \
    && git fetch --depth 1 -- origin "${OPENCODE_REF}" \
    && git checkout --detach FETCH_HEAD

RUN bun install --frozen-lockfile || bun install
ENV OPENCODE_CHANNEL=latest
ENV OPENCODE_VERSION=0.0.0-local
# Use the conservative x64 artifact even when building on a newer CPU.
RUN case "$(uname -m)" in \
      x86_64) ARCH=x64-baseline; set -- --baseline ;; \
      aarch64) ARCH=arm64; set -- ;; \
      *) echo "Unsupported OpenCode build architecture" >&2; exit 1 ;; \
    esac \
    && cd packages/opencode \
    && bun run script/build.ts --single --skip-embed-web-ui "$@" \
    && cp "dist/opencode-linux-${ARCH}/bin/opencode" /build/opencode \
    && /build/opencode --version


FROM docker.io/library/node:24-bookworm-slim AS node-runtime

# ── Stage 3: Pipeline agent ─────────────────────────────────────
FROM docker.io/library/python:3.13-slim

# Use a supported Node runtime for the Claude CLI (declares Node >=22).
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx

# Claude Code version to install, e.g. 2.1.296. Empty installs the latest
# release, as before this argument existed.
ARG CLAUDE_CODE_VERSION=

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    git \
    iproute2 \
    curl \
    ca-certificates \
    strace \
    && npm install -g "@anthropic-ai/claude-code${CLAUDE_CODE_VERSION:+@${CLAUDE_CODE_VERSION}}" \
    && python --version && node --version && claude --version \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# Copy OpenCode binary built from local source
COPY --from=opencode-builder /build/opencode /usr/local/bin/opencode
RUN chmod +x /usr/local/bin/opencode && opencode --version

WORKDIR /app

# Inject internal CA certificate (extracted at build time by 05b-build-agent.sh)
COPY internal-ca.crt /usr/local/share/ca-certificates/internal-ca.crt
RUN chmod 0644 /usr/local/share/ca-certificates/internal-ca.crt \
    && openssl x509 -in /usr/local/share/ca-certificates/internal-ca.crt -noout \
    && update-ca-certificates
ENV NODE_EXTRA_CA_CERTS=/usr/local/share/ca-certificates/internal-ca.crt

# Copy arch-query binary from builder stage
COPY --from=arch-query-builder /build/arch-query /usr/local/bin/arch-query

# Create non-root user early
RUN useradd -m -s /bin/bash pipelineagent \
    && chown pipelineagent:pipelineagent /app \
    && mkdir -p /home/pipelineagent/.config/opencode \
    && echo '{"plugin":["@mlflow/opencode@0.2.0-rc.1"]}' > /home/pipelineagent/.config/opencode/opencode.json \
    && chown -R pipelineagent:pipelineagent /home/pipelineagent/.config

# Pre-install @mlflow/opencode plugin into OpenCode's cache so it loads instantly.
# The version spec here must match the config in opencode.json exactly — OpenCode
# uses the full spec (including version) as the cache directory name.
RUN mkdir -p "/home/pipelineagent/.cache/opencode/packages/@mlflow/opencode@0.2.0-rc.1" \
    && cd "/home/pipelineagent/.cache/opencode/packages/@mlflow/opencode@0.2.0-rc.1" \
    && echo '{"name":"mlflow-opencode-cache","private":true}' > package.json \
    && npm install --save @mlflow/opencode@0.2.0-rc.1 \
    && chown -R pipelineagent:pipelineagent /home/pipelineagent/.cache

# Install uv for faster Python dependency management
RUN pip install --no-cache-dir uv

# Copy dependency files first (for Docker layer caching)
COPY --chown=pipelineagent:pipelineagent pyproject.toml uv.lock* ./

# Switch to non-root user for dependency installation
USER pipelineagent

# Install Python dependencies (will create .venv owned by pipelineagent)
RUN uv sync --frozen || uv sync

# Install agentic-ci from its source repository.
ARG AGENTIC_CI_REPO=https://github.com/opendatahub-io/agentic-ci.git
ARG AGENTIC_CI_REF=main
RUN uv pip install "git+${AGENTIC_CI_REPO}@${AGENTIC_CI_REF}" "anthropic==0.84.0" "truststore==0.10.4"
COPY --chown=pipelineagent:pipelineagent checkouts/openshell/python/ /opt/openshell/python/
COPY --chown=pipelineagent:pipelineagent checkouts/openshell/proto/ /opt/openshell/proto/
COPY --chown=pipelineagent:pipelineagent checkouts/openshell/tasks/scripts/generate_python_proto.py /opt/openshell/tasks/scripts/generate_python_proto.py
RUN cd /opt/openshell && /app/.venv/bin/python /opt/openshell/tasks/scripts/generate_python_proto.py

# Copy only necessary application files
COPY --chown=pipelineagent:pipelineagent main.py ./
COPY --chown=pipelineagent:pipelineagent src/ ./src/
COPY --chown=pipelineagent:pipelineagent scripts/ ./scripts/
COPY --chmod=0755 scripts/breadboard-strat-adapter /usr/local/bin/breadboard-strat-adapter
COPY --chmod=0755 scripts/breadboard-strat-sandbox /usr/local/bin/breadboard-strat-sandbox
COPY --chown=pipelineagent:pipelineagent .claude/ ./.claude/
COPY --chown=pipelineagent:pipelineagent var/ ./var/

# Set up Python path to find installed packages
ENV PYTHONPATH=/app:/opt/openshell/python
ENV PATH="/app/.venv/bin:${PATH}"

# Default command (will be overridden by K8s Job spec)
CMD ["python", "main.py", "--help"]
