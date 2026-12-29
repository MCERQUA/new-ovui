FROM node:22-slim

ARG AGENT_USER=agent
ARG AGENT_UID=1001
ARG AGENT_GID=1001
ARG AGENT_CLI=claude
ARG CODEX_VERSION=0.179.0
ARG CLAUDE_CODE_VERSION=2.1.358

RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    ca-certificates \
    curl \
    git \
    python3 \
    tmux \
    && rm -rf /var/lib/apt/lists/*

# Install the selected CLI at a pinned version (default: unmodified Claude Code)
RUN case "$AGENT_CLI" in \
      claude) npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" ;; \
      codex) npm install -g "@openai/codex@${CODEX_VERSION}" && codex --version ;; \
      custom) echo "Custom agent: supply your own program with AGENT_COMMAND" ;; \
      *) echo "Unknown AGENT_CLI '$AGENT_CLI'. Choose claude, codex or custom." >&2; exit 64 ;; \
    esac

# Create non-root user. Same user and group number as appuser in the app's Dockerfile (1001): the two containers
# share the pages, uploads, music and transcripts, and each must be able to change what the other one wrote.
# The app reads /run/agent-bridge/token (0640) through it; its terminal sandbox (uid 1500) stays locked out.
RUN if ! getent group "$AGENT_GID" >/dev/null 2>&1; then \
      groupadd -g "$AGENT_GID" agent-bridge; \
    fi \
    && if id -u "$AGENT_UID" >/dev/null 2>&1; then \
      existing="$(id -nu "$AGENT_UID")"; \
      usermod -l "$AGENT_USER" -d "/home/$AGENT_USER" -m -g "$AGENT_GID" "$existing" 2>/dev/null || true; \
    else \
      useradd -m -u "$AGENT_UID" -g "$AGENT_GID" -s /bin/bash "$AGENT_USER"; \
    fi

COPY bridge.py /usr/local/bin/agent-bridge.py
COPY bridge_http.py /usr/local/bin/bridge_http.py
COPY token_usage.py /usr/local/bin/token_usage.py
COPY say /usr/local/bin/say
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY AGENT.md /usr/local/share/agent/AGENT.md
COPY clis /usr/local/share/agent/clis

RUN chmod 0755 /usr/local/bin/agent-bridge.py /usr/local/bin/say /usr/local/bin/entrypoint.sh \
    && mkdir -p /workspace /run/agent-bridge /var/lib/agent-bridge \
    && chown -R "$AGENT_UID:$AGENT_GID" /workspace /run/agent-bridge /var/lib/agent-bridge /usr/local/share/agent \
    && chmod 0750 /run/agent-bridge

USER $AGENT_USER
WORKDIR /workspace

ENV LANG=C.UTF-8 \
    AGENT_CLI=${AGENT_CLI} \
    AGENT_WORKSPACE=/workspace \
    AGENT_BRIDGE_HOST=0.0.0.0 \
    AGENT_BRIDGE_PORT=18797 \
    AGENT_TOKEN_FILE=/run/agent-bridge/token \
    AGENT_STATE_DIR=/var/lib/agent-bridge \
    AGENT_CLIS_DIR=/usr/local/share/agent/clis \
    AGENT_INSTRUCTIONS_SRC=/usr/local/share/agent/AGENT.md

EXPOSE 18797

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
