#!/usr/bin/env bash
set -euo pipefail

# launchd runs with a minimal PATH; include Homebrew + system paths explicitly
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:${PATH:-}"

REPO_DIR="${ROBIN_STUDIO_DIR:-$HOME/projects/robin-studio}"
BRANCH="${ROBIN_STUDIO_BRANCH:-main}"
LOCK_DIR="/tmp/robin-studio-autodeploy.lock"

log() {
  printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

# Exit gracefully if repo isn't cloned or Docker/Colima isn't ready yet (e.g. right after reboot)
if [ ! -d "$REPO_DIR/.git" ]; then
  exit 0
fi
if ! command -v docker >/dev/null 2>&1 || ! docker info >/dev/null 2>&1; then
  exit 0
fi

# Prevent overlapping launchd ticks while a deploy/build is in progress
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  exit 0
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

cd "$REPO_DIR"

if ! git fetch origin "$BRANCH" --quiet 2>/dev/null; then
  log "WARN: git fetch origin $BRANCH failed; will retry on next tick."
  exit 0
fi

LOCAL_SHA="$(git rev-parse HEAD)"
REMOTE_SHA="$(git rev-parse "origin/$BRANCH")"

if [ "$LOCAL_SHA" = "$REMOTE_SHA" ]; then
  exit 0
fi

log "New commit detected on origin/$BRANCH: ${LOCAL_SHA:0:7} -> ${REMOTE_SHA:0:7}"
git pull --ff-only origin "$BRANCH"

export ROBIN_GIT_SHA="$(git rev-parse --short HEAD)"
log "Deploying robin-studio @ $ROBIN_GIT_SHA via docker compose up -d --build --force-recreate"
docker compose up -d --build --force-recreate
log "Deploy complete @ $ROBIN_GIT_SHA"
