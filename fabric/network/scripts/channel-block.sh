#!/usr/bin/env bash
# Creates generated/channel/<channel>.block (the channel genesis block) with configtxgen.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
export PATH="$FABRIC_BIN:$PATH"
./scripts/gen-configtx.sh
mkdir -p generated/channel
FABRIC_CFG_PATH="$PWD/generated/configtx" configtxgen -profile PharmaChannel -outputBlock "generated/channel/$CHANNEL_NAME.block" -channelID "$CHANNEL_NAME"
echo "wrote generated/channel/$CHANNEL_NAME.block"
