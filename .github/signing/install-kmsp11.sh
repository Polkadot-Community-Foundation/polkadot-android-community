#!/usr/bin/env bash
#
# Install Cloud KMS's PKCS #11 library (kmsp11) for the signing jobs of build-production.yml, and
# print the library's path.
#
# The release tarball is pinned by its sha256, and the library in it is then checked against
# its release signature with Google's public key, committed beside this script as published in
# the library's user guide at the same release. Nothing is installed system-wide: the tarball
# is unpacked under DIR.
#
# Usage: install-kmsp11.sh DIR
# Output: the absolute path of libkmsp11.so, on stdout.
# Exit: 0 installed and verified; 64 usage; any other non-zero status: a download, digest, unpack
# or signature check failed (curl's and tar's own codes pass through).

set -euo pipefail

VERSION=1.9
TARBALL="libkmsp11-${VERSION}-linux-amd64.tar.gz"
URL="https://github.com/GoogleCloudPlatform/kms-integrations/releases/download/pkcs11-v${VERSION}/${TARBALL}"
SHA256=5397f965073cd5d1e2c43e5148f102f31a7c835902f97eb41c7c9c0f1b876a40
RELEASE_KEY="$(cd "$(dirname "$0")" && pwd)/kmsp11-release-verification-public-key.pub"

fail() { echo "::error::$*" >&2; exit 1; }

[ "$#" -eq 1 ] && [ -n "$1" ] || { echo "usage: $0 DIR" >&2; exit 64; }
mkdir -p "$1"
dir="$(cd "$1" && pwd)"

curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --tlsv1.2 \
  --output "$dir/$TARBALL" "$URL"
printf '%s  %s\n' "$SHA256" "$dir/$TARBALL" | sha256sum --check --strict --quiet \
  || fail "$TARBALL does not have the pinned sha256"
tar --extract --gzip --file "$dir/$TARBALL" --directory "$dir" --no-same-owner --no-same-permissions

mapfile -t libraries < <(find "$dir" -type f -name libkmsp11.so)
[ "${#libraries[@]}" -eq 1 ] || fail "expected one libkmsp11.so in $TARBALL, found ${#libraries[@]}"
library="${libraries[0]}"
[ -f "$library.sig" ] || fail "no release signature next to $library"
openssl dgst -sha384 -verify "$RELEASE_KEY" -signature "$library.sig" "$library" > /dev/null \
  || fail "libkmsp11.so does not verify against the release verification key"

echo "$library"
