# Devnet APK signing

The new-estate devnet build (`release-dev.yml`, lane `new-estate`) is signed in CI with a key held
in Cloud KMS: it is generated there, cannot be exported, and signs only for the workflow's signing
jobs, which run on `devnet`, in the `devnet-new-estate-signing` environment, after its reviewer
approves the run. The build job never holds a token. No other build shares this key or its
certificate.

| File | What it is |
|---|---|
| `install-kmsp11.sh` | installs Cloud KMS's PKCS #11 library, pinned by sha256 and checked against its release signature |
| `kmsp11-release-signing-key.pem` | Google's public key for that signature, from the library's user guide at the pinned release |
| `unpack-apk-artifact.py` | unpacks one APK from a downloaded artifact archive, accepting only that exact file |
| `devnet-apk.crt.pem` | the signing key's certificate: the APK's signer identity (added once the `certificate` lane has made it) |

## The certificate

Android identifies an app's signer by its certificate and refuses an update signed with another;
the devnet backend and Firebase pin its SHA-256 (Firebase also its SHA-1). The certificate is
therefore made once and committed here, not made on every run:

1. Run `release-dev.yml` on `devnet` with lane `certificate` and approve the signing environment.
   The job makes a self-signed certificate for the key, signed through Cloud KMS, and shows it
   with its SHA-256 and SHA-1 in the run summary and as the `devnet-apk-certificate` artifact.
2. Commit it here as `devnet-apk.crt.pem`.
3. Lane `new-estate` on `devnet` then signs with the key and this certificate, and fails unless
   each signed APK's signer is exactly this certificate.

A new certificate for the same key, or a new key, is a new signer identity: installed builds
cannot be updated in place, and the pinned digests change.

## Approving a signing run

The approval is the gate: the key signs whatever the approved job asks it to, and the whole commit
the run is on is what gets approved. Before approving a `sign` or `certificate` job, check that the
run is on `devnet`, that its commit is the one you expect (and that `.github/workflows/release-dev.yml`
and `.github/signing/` on it are the reviewed ones), and that it was dispatched by you with the lane
you meant. Afterwards, compare the certificate digest in the run summary with the committed
certificate's (and, after the `certificate` run, with what you commit).

## The signing environment

`devnet-new-estate-signing` holds four secrets: `APK_SIGNER_WORKLOAD_IDENTITY_PROVIDER` and
`APK_SIGNER_SERVICE_ACCOUNT` (the keyless identity the jobs authenticate as), `APK_SIGNER_KEY_RING`
(the key ring given to the PKCS #11 library) and `APK_SIGNER_KEY` (the key's name). They are
identifiers rather than credentials, kept as secrets so that the logs mask them.
