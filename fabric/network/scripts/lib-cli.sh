# Helpers for running the peer CLI as a given organization and identity. Source after network.env.
ORDERER_TLS_CA="$PWD/organizations/ordererOrganizations/$DOMAIN/orderers/orderer.$DOMAIN/tls/ca.crt"

# peer_as <org> <Admin|appuser> <peer arguments...>
peer_as() {
  local o=$1 who=$2; shift 2
  local dom="$o.$DOMAIN" base="$PWD/organizations/peerOrganizations/$o.$DOMAIN"
  local id="appuser@$dom"; [ "$who" = Admin ] && id="Admin@$dom"
  FABRIC_CFG_PATH="$FABRIC_CFG_DIR" CORE_PEER_TLS_ENABLED=true CORE_PEER_LOCALMSPID="${ORG_MSP[$o]}" \
  CORE_PEER_MSPCONFIGPATH="$base/users/$id/msp" CORE_PEER_TLS_ROOTCERT_FILE="$base/peers/peer0.$dom/tls/ca.crt" \
  CORE_PEER_ADDRESS="localhost:${PEER_PORT[$o]}" peer "$@"
}

# peer_flags <org> ...: --peerAddresses/--tlsRootCertFiles pairs for the given endorsing organizations.
peer_flags() {
  local o
  for o in "$@"; do
    printf -- '--peerAddresses\nlocalhost:%s\n--tlsRootCertFiles\n%s\n' "${PEER_PORT[$o]}" \
      "$PWD/organizations/peerOrganizations/$o.$DOMAIN/peers/peer0.$o.$DOMAIN/tls/ca.crt"
  done
}

# signature_policy <n>: OutOf(n, 'ManufacturerMSP.peer', ...)
signature_policy() {
  local p="OutOf($1" o
  for o in "${ORGS[@]}"; do p+=",'${ORG_MSP[$o]}.peer'"; done
  echo "$p)"
}

# retry_leader <command...>: right after channel creation the orderer may answer "no Raft leader" for a few seconds.
# Retries only for that condition and prints the command's output either way.
retry_leader() {
  local out i
  for i in $(seq 1 20); do
    if out="$("$@" 2>&1)"; then printf '%s\n' "$out"; return 0; fi
    if grep -q "no Raft leader\|SERVICE_UNAVAILABLE" <<<"$out"; then sleep 2; continue; fi
    printf '%s\n' "$out"; return 1
  done
  printf '%s\n' "$out"; return 1
}

# NOTE: --waitForEvent makes the CLI wait until the transaction is COMMITTED (and fails if it was invalidated, e.g. by an
# MVCC read conflict). Without it the CLI returns as soon as the orderer accepts the transaction, and back-to-back
# transactions that touch the same keys end up in one block and conflict.
# cc_invoke <caller-org> <comma-separated endorsing orgs> <json>   (as the caller's appuser)
cc_invoke() {
  local caller=$1 endorsers=$2 json=$3 flags=()
  mapfile -t flags < <(IFS=, read -ra E <<<"$endorsers"; peer_flags "${E[@]}")
  retry_leader peer_as "$caller" appuser chaincode invoke -o "localhost:$ORDERER_PORT" --ordererTLSHostnameOverride "orderer.$DOMAIN" \
    --tls --cafile "$ORDERER_TLS_CA" -C "$CHANNEL_NAME" -n "$CC_NAME" --waitForEvent "${flags[@]}" -c "$json"
}

# cc_query <caller-org> <json>
cc_query() { peer_as "$1" appuser chaincode query -C "$CHANNEL_NAME" -n "$CC_NAME" -c "$2"; }
