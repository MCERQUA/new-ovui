#!/bin/bash
# bump-openclaw-version.sh — Update the pinned openclaw version in all current pin locations.
#
# Usage: bash bump-openclaw-version.sh 2026.3.31
#
# Updates all three pin paths atomically so they never drift:
#   1. plugins/openclaw/compose.yml          (Docker Compose add-on default)
#   2. plugins/openclaw/container/Dockerfile (add-on image build default)
#   3. app/talk/gateways/compat.py           (protocol-compat tested version)

set -e

NEW_VERSION="$1"

if [ -z "$NEW_VERSION" ]; then
  echo "Usage: bash bump-openclaw-version.sh <version>"
  echo "Example: bash bump-openclaw-version.sh 2026.3.31"
  exit 1
fi

# Validate format: YYYY.M.D or YYYY.M.DD
if ! echo "$NEW_VERSION" | grep -qE '^[0-9]{4}\.[0-9]+\.[0-9]+$'; then
  echo "Error: version must be in YYYY.M.D format (e.g. 2026.3.24)"
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"
cd "$REPO"

COMPOSE="plugins/openclaw/compose.yml"
DOCKERFILE="plugins/openclaw/container/Dockerfile"
COMPAT="app/talk/gateways/compat.py"

# Show current versions before changing
echo "Updating openclaw version to $NEW_VERSION ..."
echo ""

# 1. plugins/openclaw/compose.yml
OLD=$(grep "OPENCLAW_VERSION:-" "$COMPOSE" | grep -o '[0-9]\{4\}\.[0-9]*\.[0-9]*' | head -1)
sed -i "s/OPENCLAW_VERSION:-[0-9]*\.[0-9]*\.[0-9]*/OPENCLAW_VERSION:-${NEW_VERSION}/" "$COMPOSE"
echo "  plugins/openclaw/compose.yml:          $OLD -> $NEW_VERSION"

# 2. plugins/openclaw/container/Dockerfile
OLD=$(grep "OPENCLAW_VERSION=" "$DOCKERFILE" | grep -o '[0-9]\{4\}\.[0-9]*\.[0-9]*' | head -1)
sed -i "s/OPENCLAW_VERSION=[0-9]*\.[0-9]*\.[0-9]*/OPENCLAW_VERSION=${NEW_VERSION}/" "$DOCKERFILE"
echo "  plugins/openclaw/container/Dockerfile: $OLD -> $NEW_VERSION"

# 3. app/talk/gateways/compat.py
OLD=$(grep 'OPENCLAW_TESTED_VERSION = ' "$COMPAT" | grep -o '[0-9]\{4\}\.[0-9]*\.[0-9]*' | head -1)
sed -i "s/OPENCLAW_TESTED_VERSION = \"[0-9]*\.[0-9]*\.[0-9]*\"/OPENCLAW_TESTED_VERSION = \"${NEW_VERSION}\"/" "$COMPAT"
echo "  app/talk/gateways/compat.py:           $OLD -> $NEW_VERSION"

echo ""
echo "All 3 pin locations updated. Verify with:"
echo "  grep -r '$NEW_VERSION' $COMPOSE $DOCKERFILE $COMPAT"
echo ""
echo "Then commit:"
echo "  git add $COMPOSE $DOCKERFILE $COMPAT"
echo "  git commit -m \"chore: bump openclaw to $NEW_VERSION\""
