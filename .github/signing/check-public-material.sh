#!/usr/bin/env bash
#
# Check that a signing folder holds public material only. Every entry must be a regular file
# with a plain name ([A-Za-z0-9._-]) and be one of:
# - a certificate, *-public-cert.crt: exactly OpenSSL's PEM encoding of one certificate;
# - a public key, *-public-key.pub: exactly OpenSSL's PEM encoding of one public key;
# - a listed non-key file: UTF-8 text with no NUL byte and no PEM block.
# No file may hold a private key's PEM or OpenSSH header. A certificate or public key must equal
# OpenSSL's re-encoding byte for byte, so nothing rides along after the block. This checks
# format, not intent: base64 pasted into a listed file without a PEM header is review's to catch.
# Only the folder's top level is read; a subdirectory fails. An entry that cannot be read fails.
# The patterns are written so that this script does not match itself.
#
# Usage: check-public-material.sh DIR
# Output: one ::error annotation per failing entry.
# Exit: 0 every entry passes; 1 an entry fails; 64 usage. Side effects: none.
# Example: .github/signing/check-public-material.sh .github/signing

set -euo pipefail
# Byte semantics everywhere: the name rule's ranges are ASCII whatever the caller's locale.
export LC_ALL=C

[ "$#" -eq 1 ] && [ -d "$1" ] && [ -r "$1" ] && [ -x "$1" ] || { echo "usage: $0 DIR" >&2; exit 64; }

status=0
fail() { echo "::error::$1 $2"; status=1; }

# Whether a file holds a pattern, with an unreadable file reported as a failure rather than
# counted as no match. Returns 0 when the file was read and holds no match.
lacks() { # <file> <pattern> <message when found>
  local rc=0
  grep -a -q -e "$2" -- "$1" || rc=$?
  case "$rc" in
    0) fail "$1" "$3"; return 1 ;;
    1) return 0 ;;
    *) fail "$1" "cannot be read"; return 1 ;;
  esac
}

shopt -s nullglob dotglob
for path in "$1"/*; do
  name="${path##*/}"
  # Plain names only: names are printed into the annotations, which the runner parses line by
  # line, and a name with spaces, control or lookalike characters is hard to review.
  if [[ ! "$name" =~ ^[A-Za-z0-9._-]+$ ]]; then
    fail "$(printf '%q' "$path")" "has a name outside [A-Za-z0-9._-]"
    continue
  fi
  if [ -L "$path" ] || [ ! -f "$path" ]; then
    fail "$path" "is not a regular file"
    continue
  fi
  lacks "$path" 'PRIVATE[ ]KEY' "holds a private key marker" || continue
  case "$name" in
    *-public-cert.crt)
      openssl x509 -in "$path" 2> /dev/null | cmp -s - "$path" \
        || fail "$path" "is not exactly one PEM certificate"
      ;;
    *-public-key.pub)
      openssl pkey -pubin -in "$path" -pubout 2> /dev/null | cmp -s - "$path" \
        || fail "$path" "is not exactly one PEM public key"
      ;;
    README.md | check-public-material.sh | install-kmsp11.sh | unpack-apk-artifact.py \
      | scan-apk-secrets.py | bip39-english-wordlist.txt)
      # shellcheck disable=SC2094 # tr and cmp both only read the file
      if ! iconv -f UTF-8 -t UTF-8 "$path" > /dev/null 2>&1 \
        || ! tr -d '\000' < "$path" | cmp -s - "$path"; then
        fail "$path" "is not UTF-8 text without NUL bytes"
      else
        lacks "$path" '-----BEGIN[ ]' "holds a PEM block; certificates and public keys go in files of their own" || true
      fi
      ;;
    *)
      fail "$path" "is not a *-public-cert.crt certificate, a *-public-key.pub public key or a listed file"
      ;;
  esac
done

exit "$status"
