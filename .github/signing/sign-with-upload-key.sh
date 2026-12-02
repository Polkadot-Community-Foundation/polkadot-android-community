#!/usr/bin/env bash
#
# Sign a JAR-format file (an Android App Bundle, or the certificate lane's self-test JAR) with the
# production upload key through Cloud KMS's PKCS #11 library, and check the result.
#
# The key never leaves Cloud KMS: jarsigner reaches it through SunPKCS11 and kmsp11, which is
# given the key ring and the committed certificate (KMS_PKCS11_CONFIG). The library lists every
# key of the ring, so the ring holds this key only, and its keystore must show exactly one private
# key entry. The signed file must then hold exactly one signature, which jarsigner verifies and
# whose certificate is CERTIFICATE. Nothing secret passes through here: the PIN jarsigner asks for
# is ignored by the library, and access is the federated identity's.
#
# Usage: sign-with-upload-key.sh LIBRARY CERTIFICATE IN OUT
#   LIBRARY      path of libkmsp11.so (install-kmsp11.sh)
#   CERTIFICATE  the upload key's certificate, PEM
#   IN           the unsigned file; it must hold no signature
#   OUT          where the signed file goes; it must not exist yet
# Environment: KMS_PKCS11_CONFIG (kmsp11's configuration: the ring, and CERTIFICATE under certs),
#   GOOGLE_APPLICATION_CREDENTIALS (the signing identity), JAVA_HOME.
# Output: progress and one ::error annotation on failure; the signer certificate's SHA-256 last,
#   on stdout. Exit: 0 signed and verified; 64 usage; 1 a check failed, and OUT is not written.
# Example: sign-with-upload-key.sh "$KMSP11_LIBRARY" .github/signing/production-upload-public-cert.crt app.aab signed/app.aab

set -euo pipefail
export LC_ALL=C

fail() { echo "::error::$*" >&2; exit 1; }

[ "$#" -eq 4 ] || { echo "usage: $0 LIBRARY CERTIFICATE IN OUT" >&2; exit 64; }
library="$1" certificate="$2" in="$3" out="$4"
[ -f "$library" ] || fail "no PKCS #11 library at $library"
[ -f "$in" ] || fail "nothing to sign at $in"
[ ! -e "$out" ] && [ ! -L "$out" ] || fail "$out exists already"
[ -n "${KMS_PKCS11_CONFIG:-}" ] && [ -f "$KMS_PKCS11_CONFIG" ] || fail "KMS_PKCS11_CONFIG does not name the library's configuration"
[ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/jarsigner" ] && [ -x "$JAVA_HOME/bin/keytool" ] \
  || fail "no jarsigner and keytool under JAVA_HOME"
expected="$(openssl x509 -in "$certificate" -outform DER 2> /dev/null | sha256sum | cut -d' ' -f1)" \
  && [ "$expected" != "$(printf '' | sha256sum | cut -d' ' -f1)" ] || fail "$certificate is not a PEM certificate"

work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

# Signature files a JAR signer leaves under META-INF/, in any letter case.
signature_files() { unzip -Z1 "$1" | grep -i -E '^META-INF/[^/]+\.(SF|RSA|DSA|EC)$' || true; }

[ -z "$(signature_files "$in")" ] || fail "$in is signed already"

provider="$work/sunpkcs11.cfg"
printf 'name = kmsp11\nlibrary = %s\n' "$library" > "$provider"
store=(-keystore NONE -storetype PKCS11 -addprovider SunPKCS11 -providerArg "$provider" -storepass unused)

# The alias SunPKCS11 gives the key (its label in the library). Exactly one entry, a private key
# with its certificate; anything else means the ring or the configuration is not what is expected.
listing="$("$JAVA_HOME/bin/keytool" -list -v "${store[@]}")" || fail "keytool cannot open the PKCS #11 keystore"
mapfile -t aliases < <(sed -n 's/^Alias name: //p' <<< "$listing")
[ "${#aliases[@]}" -eq 1 ] || fail "the PKCS #11 keystore holds ${#aliases[@]} entries, not one"
[ "$(grep -c '^Entry type: PrivateKeyEntry$' <<< "$listing")" -eq 1 ] \
  || fail "the PKCS #11 keystore's entry is not a private key with its certificate"
alias="${aliases[0]}"
echo "signing as PKCS #11 entry '$alias'"

# SHA256withRSA names the digest the key fixes, whatever its size (jarsigner's default for a 4096-bit
# RSA key is SHA384withRSA, which the key would refuse).
"$JAVA_HOME/bin/jarsigner" "${store[@]}" -sigalg SHA256withRSA -digestalg SHA-256 \
  -signedjar "$work/signed" "$in" "$alias" || fail "jarsigner could not sign $in"

# Verified against a keystore that holds the committed certificate alone, as a trusted entry named
# by its alias: the certificate is then the trust anchor (a self-signed signer is otherwise always
# an error under -strict), and every entry must be signed by it. -strict turns every warning that
# matters (unsigned entries, a signer that is not this one, a disabled algorithm, dates) into a
# non-zero exit, so only a clean 0 passes.
"$JAVA_HOME/bin/keytool" -importcert -noprompt -alias upload -file "$certificate" \
  -keystore "$work/trust.p12" -storetype PKCS12 -storepass verify > /dev/null \
  || fail "the certificate cannot be put in a verification keystore"
rc=0
report="$("$JAVA_HOME/bin/jarsigner" -verify -strict -keystore "$work/trust.p12" -storetype PKCS12 \
  -storepass verify "$work/signed" upload 2>&1)" || rc=$?
if [ "$rc" -ne 0 ] || ! grep -qx 'jar verified.' <<< "$report"; then
  printf '%s\n' "$report" >&2
  fail "the signed file does not verify against the committed certificate (jarsigner exit $rc)"
fi

mapfile -t found < <(signature_files "$work/signed")
blocks=() sfs=()
for f in "${found[@]}"; do
  case "${f^^}" in
    *.SF) sfs+=("$f") ;;
    *) blocks+=("$f") ;;
  esac
done
[ "${#sfs[@]}" -eq 1 ] && [ "${#blocks[@]}" -eq 1 ] \
  || fail "the signed file holds ${#sfs[@]} signature files and ${#blocks[@]} signature blocks, not one of each"

unzip -p "$work/signed" "${blocks[0]}" | openssl pkcs7 -inform DER -print_certs > "$work/certs.pem" \
  || fail "the signature block cannot be read"
[ "$(grep -c -- '-----BEGIN[ ]CERTIFICATE-----' "$work/certs.pem")" -eq 1 ] \
  || fail "the signature block does not hold exactly one certificate"
got="$(openssl x509 -in "$work/certs.pem" -outform DER | sha256sum | cut -d' ' -f1)"
[ "$got" = "$expected" ] || fail "the file is signed by $got, not by the committed certificate $expected"

mv -- "$work/signed" "$out"
echo "$expected"
