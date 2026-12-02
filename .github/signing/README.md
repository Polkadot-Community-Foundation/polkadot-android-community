# Production upload signing

`build-production.yml` with `signing: upload-key` builds the production app bundle and signs it for
Google Play in a separate job, `sign-upload`, which runs only after the `production-signing`
environment's approval. No build output of this lane becomes a GitHub Actions artifact. The signed
bundle is uploaded to Play by hand.

Everything in this folder is public: a certificate (`*-public-cert.crt`), a public key
(`*-public-key.pub`) and the files below. No private key is ever kept here.
`check-public-material.sh` (CI: `signing-public-material.yml`) fails on any entry that is not a
plainly named regular file listed in it or named as one of these; on a certificate or public key
that is not exactly one PEM block; on a private key's PEM or OpenSSH header in any file; and on a
listed file that is not UTF-8 text or holds a PEM block.

| File | What it is |
|---|---|
| `production-upload-public-cert.crt` | the app's upload certificate, as Google Play has registered it (SHA-256 `2D:61:57:18:C8:BF:47:34:DF:65:89:80:DF:E1:BA:9B:43:1C:E5:30:95:7D:6F:C0:C1:70:1D:E5:92:1A:05:68`) |
| `install-kmsp11.sh` | installs the PKCS #11 library the signing job uses, pinned by sha256 and checked against its release signature |
| `kmsp11-release-verification-public-key.pub` | the library publisher's public key for that signature, as published with the pinned release |
| `sign-with-upload-key.sh` | signs a bundle with `jarsigner` through the library, then checks that it verifies and that its one signer is the certificate above |
| `gcs-create-object.sh` | stores a file as a new object, refused if the name is taken |
| `check-public-material.sh` | checks that this folder holds only certificates, public keys, this README and the files listed here |

## The certificate

The upload certificate is Play's: Play checks every uploaded bundle against it, then signs what it
delivers with the app signing key it holds. Installs never carry this certificate. It is committed
here as Play Console shows it (App integrity, Play app signing, Upload key certificate), and
`sign-upload` fails unless the signed bundle's one signer is exactly this certificate. A new upload
key means a new certificate here and an upload key reset at Play.

## A signing run

Dispatch on `production`, with `signing: upload-key`, `ref` empty and `version_code` above every
versionCode Play has seen for this app (App bundle explorer). The build refuses a tag, a `ref`, a
missing or oversized `version_code`, and a bundle that does not carry the pinned passkey domain.
It also refuses until `PLAY_PASSKEY_RP_ID` in `build-production.yml` names that same domain: a
shipped app's passkey domain can never change, so the domain a Play build carries is set there,
once chosen, in a reviewed change of its own. While `PLAY_UPLOAD_NOTE` is set, the bundle is for
signing only: every upload-key run's summary says "sign-only, not for Play upload", and such a
bundle is not to be uploaded to any Play track.

Before approving `sign-upload`, check that the run was dispatched by you on `production`, that the
commit in the build job's summary is the one you expect (with `.github/workflows/build-production.yml`
and `.github/signing/` the reviewed ones), and that this is the run's first attempt: a re-run
cannot sign, so a failed run is dispatched again. The job itself refuses a commit that is no longer
the branch's head.

Afterwards, the run summary names the signed bundle, its passkey domain, and its SHA-256 and the
certificate's. Fetch it and check that SHA-256. Upload it to the track you mean in Play Console
only if the summary does not say "sign-only".

A run that ends "Signed, not confirmed stored" made its signature but could not confirm storing the
bundle. Look for the object it names: if it is there with that SHA-256, it is the signed bundle
(such a run is not tagged); if it is there with another SHA-256, report it; if it is not there,
dispatch again.
