#!/usr/bin/env bash
# Register and enroll every identity. Each organization gets: an admin, peer0, and an application
# user ("appuser"). Admin and appuser certificates carry the attribute role=<org key>.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
source network.env
export PATH="$FABRIC_BIN:$PATH"
command -v fabric-ca-client >/dev/null || { echo "fabric-ca-client not found; set FABRIC_BIN"; exit 1; }
ORGDIR="$PWD/organizations"

node_ous() { # $1 port, $2 caname, $3 orderer-ou-line-enabled
  cat << YAML
NodeOUs:
  Enable: true
  ClientOUIdentifier:
    Certificate: cacerts/localhost-$1-$2.pem
    OrganizationalUnitIdentifier: client
  PeerOUIdentifier:
    Certificate: cacerts/localhost-$1-$2.pem
    OrganizationalUnitIdentifier: peer
  AdminOUIdentifier:
    Certificate: cacerts/localhost-$1-$2.pem
    OrganizationalUnitIdentifier: admin
  OrdererOUIdentifier:
    Certificate: cacerts/localhost-$1-$2.pem
    OrganizationalUnitIdentifier: orderer
YAML
}

# Enrolls id $2/$3 at the CA of org key $1 into MSP dir $4, optionally with the TLS profile.
enroll() { # org id secret mspdir host [tls]
  local o=$1 id=$2 secret=$3 dir=$4 host=$5 profile=${6:-}
  local port="${CA_PORT[$o]}" tlsca="$ORGDIR/fabric-ca/$o/ca-cert.pem"
  local extra=()
  [ -n "$host" ] && extra+=(--csr.hosts "$host" --csr.hosts localhost)
  [ "$profile" = tls ] && extra+=(--enrollment.profile tls)
  fabric-ca-client enroll -u "https://$id:$secret@localhost:$port" --caname "ca-$o" -M "$dir" \
    "${extra[@]}" --tls.certfiles "$tlsca"
}
register() { # org id secret type [attrs]
  local o=$1 id=$2 secret=$3 type=$4 attrs=${5:-}
  local args=(--caname "ca-$o" --id.name "$id" --id.secret "$secret" --id.type "$type" --tls.certfiles "$ORGDIR/fabric-ca/$o/ca-cert.pem")
  [ -n "$attrs" ] && args+=(--id.attrs "$attrs")
  fabric-ca-client register "${args[@]}"
}

# Copies the TLS material of a node into the layout the Fabric binaries expect.
finish_tls() { # nodedir
  cp "$1"/tls/tlscacerts/* "$1/tls/ca.crt"
  cp "$1"/tls/signcerts/* "$1/tls/server.crt"
  cp "$1"/tls/keystore/* "$1/tls/server.key"
}

for o in "${ORGS[@]}"; do
  dom="$o.$DOMAIN"; port="${CA_PORT[$o]}"; caname="ca-$o"
  base="$ORGDIR/peerOrganizations/$dom"
  tlsca="$ORGDIR/fabric-ca/$o/ca-cert.pem"
  echo "== $o ($dom)"
  mkdir -p "$base"
  export FABRIC_CA_CLIENT_HOME="$base"
  fabric-ca-client enroll -u "https://admin:adminpw@localhost:$port" --caname "$caname" --tls.certfiles "$tlsca"
  node_ous "$port" "$caname" > "$base/msp/config.yaml"

  register "$o" peer0 peer0pw peer
  register "$o" appuser appuserpw client "role=$o:ecert"
  register "$o" "${o}admin" "${o}adminpw" admin "role=$o:ecert"

  peerdir="$base/peers/peer0.$dom"
  enroll "$o" peer0 peer0pw "$peerdir/msp" "peer0.$dom"
  cp "$base/msp/config.yaml" "$peerdir/msp/config.yaml"
  enroll "$o" peer0 peer0pw "$peerdir/tls" "peer0.$dom" tls
  finish_tls "$peerdir"

  mkdir -p "$base/msp/tlscacerts" "$base/tlsca" "$base/ca"
  cp "$peerdir"/tls/tlscacerts/* "$base/msp/tlscacerts/ca.crt"
  cp "$peerdir"/tls/tlscacerts/* "$base/tlsca/tlsca.$dom-cert.pem"
  cp "$peerdir"/msp/cacerts/* "$base/ca/ca.$dom-cert.pem"

  enroll "$o" appuser appuserpw "$base/users/appuser@$dom/msp" ""
  cp "$base/msp/config.yaml" "$base/users/appuser@$dom/msp/config.yaml"
  enroll "$o" "${o}admin" "${o}adminpw" "$base/users/Admin@$dom/msp" ""
  cp "$base/msp/config.yaml" "$base/users/Admin@$dom/msp/config.yaml"
done

echo "== orderer organization"
dom="$DOMAIN"; port="${CA_PORT[orderer]}"; caname="ca-orderer"
base="$ORGDIR/ordererOrganizations/$dom"; tlsca="$ORGDIR/fabric-ca/orderer/ca-cert.pem"
mkdir -p "$base"
export FABRIC_CA_CLIENT_HOME="$base"
fabric-ca-client enroll -u "https://admin:adminpw@localhost:$port" --caname "$caname" --tls.certfiles "$tlsca"
node_ous "$port" "$caname" > "$base/msp/config.yaml"
register orderer orderer ordererpw orderer
register orderer ordereradmin ordereradminpw admin
od="$base/orderers/orderer.$dom"
enroll orderer orderer ordererpw "$od/msp" "orderer.$dom"
cp "$base/msp/config.yaml" "$od/msp/config.yaml"
enroll orderer orderer ordererpw "$od/tls" "orderer.$dom" tls
finish_tls "$od"
mkdir -p "$od/msp/tlscacerts" "$base/msp/tlscacerts"
cp "$od"/tls/tlscacerts/* "$od/msp/tlscacerts/tlsca.$dom-cert.pem"
cp "$od"/tls/tlscacerts/* "$base/msp/tlscacerts/tlsca.$dom-cert.pem"
enroll orderer ordereradmin ordereradminpw "$base/users/Admin@$dom/msp" ""
cp "$base/msp/config.yaml" "$base/users/Admin@$dom/msp/config.yaml"
echo "All identities enrolled under $ORGDIR"
