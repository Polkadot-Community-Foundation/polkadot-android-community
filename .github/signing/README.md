# Production upload signing

`build-production.yml` with `signing: upload-key` signs the production app bundle for Google Play
with the **upload key**, held in Cloud KMS: it is generated there, cannot be exported, and signs
only for the workflow's signing jobs, which run on `production`, in the `production-signing`
environment, after its reviewer approves the run. The build job never holds that identity; it
hands the unsigned bundle to the signing job through a private bucket, because Actions artifacts
are public in this repository. The signed bundle goes back to that bucket and is uploaded to
Play by hand.

The upload key is not the app's signing key. Play checks an uploaded bundle against the upload
certificate it has registered, then signs every APK it delivers with its own app signing key.
Devices see only Play's key, so replacing the upload key does not affect installed apps; Play
must register the new certificate first ("Request upload key reset" in Play Console).

Everything in this folder is public: a certificate (`*-public-cert.crt`), a public key
(`*-public-key.pub`) and the files below. No private key is ever kept here.
`check-public-material.sh` (CI: `signing-public-material.yml`) fails on any entry that is not a
plainly named regular file listed in it or named as one of these; on a certificate or public key
that is not exactly one PEM block; on a private key's PEM or OpenSSH header in any file; and on a
listed file that is not UTF-8 text or holds a PEM block.

| File | What it is |
|---|---|
| `install-kmsp11.sh` | installs Cloud KMS's PKCS #11 library, pinned by sha256 and checked against its release signature |
| `kmsp11-release-verification-public-key.pub` | Google's public key for that signature, from the library's user guide at the pinned release |
| `sign-with-upload-key.sh` | signs a bundle (or the certificate lane's test JAR) with `jarsigner` through the library, then checks that it verifies and that its one signer is the committed certificate |
| `gcs-create-object.sh` | uploads a file as a new object through Cloud Storage's JSON API, refused if the name is taken; it needs permission to create objects only |
| `check-public-material.sh` | checks that this folder holds only certificates, public keys, this README and the files listed here |
| `production-upload-public-cert.crt` | the upload key's certificate, once made by the `upload-certificate` lane; not here yet |

## The certificate

1. Run `build-production.yml` on `production` with `signing: upload-certificate` and approve the
   signing environment. The job makes a self-signed certificate for the key, signed through Cloud
   KMS, signs and verifies a throwaway JAR with it exactly as a bundle is signed, and shows the
   certificate with its SHA-256 and SHA-1 in the run summary. It uploads nothing.
2. Commit it here as `production-upload-public-cert.crt`. The lane refuses to run again while any
   certificate is in this folder.
3. Before Play sees it, check in your own terminal that its public key is the key version's
   public key as Cloud KMS returns it to an account allowed to read it: a swapped certificate
   would register someone else's key.
4. In Play Console, App integrity, Play app signing: "Request upload key reset" with this PEM
   file. Until Play confirms the new upload key, it refuses bundles signed with it.

A new certificate, or a new key, needs another upload key reset.

## A signing run

Dispatch on `production`, with `signing: upload-key`, `ref` empty and `version_code` above every
versionCode Play has seen for this app (App bundle explorer). The build refuses a tag, a `ref`, a
missing or oversized `version_code`, and a bundle that does not carry the pinned passkey domain.
It also refuses until `PLAY_PASSKEY_RP_ID` in `build-production.yml` names that same domain: a
shipped app's passkey domain can never change, so the domain a Play build carries is set there,
once chosen, in a reviewed change of its own.

Approving the `sign-upload` job is the gate: the key signs whatever that job is given, and what
it is given is the head of `production` built by this run. Before approving, check that the run
was dispatched by you on `production`, that the commit in the build job's summary is the one you
expect (with `.github/workflows/build-production.yml` and `.github/signing/` the reviewed ones),
and that this is the run's first attempt: a re-run cannot sign, so a failed run is dispatched
again. The job itself refuses a commit that is no longer the branch's head.

Afterwards, the run summary shows the signed bundle's object name in the hand-off bucket, its
SHA-256 and the certificate's. Download it, check that SHA-256, and upload it to the track you
mean in Play Console.

A run that ends "Signed, not confirmed stored" made its signature but could not confirm the
upload. Look for the object it names in the bucket: if it is there with that SHA-256, it is the
signed bundle (such a run is not tagged); if not, dispatch again.

## The environments

`production-signing` holds the signing identity's four `UPLOAD_SIGNER_*` secrets (the provider,
the service account, the key ring and the key) and `ANDROID_BUILD_BUCKET`. `production` holds
`ANDROID_BUILD_BUCKET` and `ANDROID_BUILD_WORKLOAD_IDENTITY_PROVIDER` for the build job's upload.
They are identifiers rather than credentials, kept as secrets so that the logs mask them.
