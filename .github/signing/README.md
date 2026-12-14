# Production signing

This folder serves two of `build-production.yml`'s signing lanes, each with its own key, reached
through the PKCS #11 library below, in its own environment: the Google Play bundle (flavor `gp`)
with the upload key, and the APK without Google Play services (flavor `vanilla`) with the vanilla
APK key. A run builds one flavor, so it reaches one lane's environment and never both. Neither
lane's output becomes a GitHub Actions artifact or a release.

## Upload key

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
| `production-nogms-apk-public-cert.crt` | the vanilla APK key's certificate: the signer identity of the APK without Google Play services, made once by `signing: apk-key-certificate` (SHA-256 `13:76:4C:26:C2:11:99:C6:5D:78:F4:CE:E8:8B:13:38:5E:D9:25:C7:32:EA:8C:09:AD:BD:22:F2:08:B9:C0:3A`) |
| `install-kmsp11.sh` | installs the PKCS #11 library the signing jobs use, pinned by sha256 and checked against its release signature |
| `kmsp11-release-verification-public-key.pub` | the library publisher's public key for that signature, as published with the pinned release |
| `sign-with-upload-key.sh` | signs a bundle with `jarsigner` through the library, then checks that it verifies and that its one signer is the certificate above |
| `gcs-create-object.sh` | stores a file as a new object, refused if the name is taken |
| `check-public-material.sh` | checks that this folder holds only certificates, public keys, this README and the files listed here |

### The certificate

The upload certificate is Play's: Play checks every uploaded bundle against it, then signs what it
delivers with the app signing key it holds. Installs never carry this certificate. It is committed
here as Play Console shows it (App integrity, Play app signing, Upload key certificate), and
`sign-upload` fails unless the signed bundle's one signer is exactly this certificate. A new upload
key means a new certificate here and an upload key reset at Play.

### A signing run

Dispatch on `production`, with `signing: upload-key`, `ref` empty and `version_code` above every
versionCode Play has seen for this app (App bundle explorer). The build refuses a tag, a `ref`, a
missing or oversized `version_code`, and a bundle that does not carry the pinned passkey domain.
It also refuses until `PLAY_PASSKEY_RP_ID` in `build-production.yml` names that same domain: a
shipped app's passkey domain can never change, so the domain a Play build carries is set there,
once chosen, in a reviewed change of its own. While `PLAY_UPLOAD_NOTE` is set, the bundle is for
signing only: every upload-key run's summary says "sign-only, not for Play upload", and such a
bundle is not to be uploaded to any Play track.

The `tag` job then tags the built commit with the dated `production/*` tag and
`play/<versionName>-<versionCode>`. Those tags never move, so a later run with a versionCode already
tagged under `play/` is refused before it builds. If only `tag` fails, do not dispatch again, which
would sign that versionCode a second time: for a transient error use "Re-run failed jobs", which tags
the build already signed; if the push was refused, check whether the tag exists, and otherwise have
a repository admin tag the run's commit by hand.

Signing runs queue one at a time per lane (`upload-key`, `apk-key`), whatever their `ref`, so a
versionCode cannot pass the check in two runs at once. GitHub keeps one waiting run per queue: a
further dispatch cancels the waiting one, and a run left waiting for its approval holds up its lane
until it is approved, rejected or cancelled.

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

## Vanilla APK key

`build-production.yml` with `flavor: vanilla` and `signing: apk-key` builds the production APK
without Google Play services (`vanillaRelease`, application id `io.pcf.polkadotapp`), unsigned,
and hands it to a separate job, `sign-apk`, which runs only after the `production-apk-signing`
environment's approval. It aligns the APK (native libraries on 16 KiB pages), signs it with its own
EC P-256 key (APK Signature Scheme v2 and v3; the app's minSdk needs no v1), checks the result, and
stores the signed APK in the private bucket
under `android-nogms/signed/<run>-<attempt>/`. Nothing is published: the APK is released by hand.
The `tag` job tags the commit it was built from `nogms/<versionName>-<versionCode>`; as for `play/`,
a versionCode already tagged is refused before it builds, and a failed `tag` alone is re-run, not
dispatched again.

### The certificate

Android identifies an app's signer by its certificate and refuses an update signed by another, so
the certificate is made once and committed here, not made on every run:

1. Dispatch on `production` with `flavor: vanilla`, `signing: apk-key-certificate`, `ref` and
   `version_code` empty, and approve `production-apk-signing`. The job makes a self-signed
   certificate (`O=PCF`, 30 years) for the key, signed by the key itself, and shows it in the log
   and the run summary with its SHA-256 and SHA-1 and the key version it certifies. It refuses to
   run while `production-nogms-apk-public-cert.crt` exists, fails unless the key has exactly one
   usable version, and fails if any certificate here already holds the key.
2. Commit it here as `production-nogms-apk-public-cert.crt`, in a reviewed change of its own.
3. `signing: apk-key` then signs under it, and fails unless the signed APK's one signer is exactly
   this certificate.

A new certificate for the same key, or a new key, is a new signer identity: installed APKs cannot
be updated in place.

### A signing run

Dispatch on `production`, with `flavor: vanilla`, `signing: apk-key` and `version_code` above that
of every APK already released. `ref` is empty to build the branch's head, or a `production/*` tag
to rebuild that commit; the workflow and this folder always come from the dispatched `production`
commit, and the `resolve` job's summary names the commit and tag built. `sign-apk` refuses an empty
`ref` that is no longer the branch's head, a tag that no longer names the built commit or whose
commit was never the branch's head (it must be on the branch's first-parent history, not only
merged into it), an APK that is not `io.pcf.polkadotapp` at that `version_code`, one that arrives
signed, and a re-run.

Before approving `sign-apk`, check that the run was dispatched by you on `production`, with the
`ref` and `version_code` you meant, and that the commit in the `resolve` job's summary is the one you
expect. Afterwards, the run summary names the signed APK's object and its SHA-256 and the
certificate's; fetch it and check that SHA-256 before releasing it.

A run that ends "Signed, not confirmed stored" is read as for the upload key above.

### The signing environment

`production-apk-signing` holds five secrets: `APK_SIGNER_WORKLOAD_IDENTITY_PROVIDER` and
`APK_SIGNER_SERVICE_ACCOUNT` (the keyless identity the jobs authenticate as), `APK_SIGNER_KEY_RING`
(the key ring given to the PKCS #11 library), `APK_SIGNER_KEY` (the key's name) and
`ANDROID_BUILD_BUCKET` (the private bucket). They are identifiers rather than credentials, kept as
secrets so that the logs mask them.

The lane has its own top-level prefixes in the bucket, apart from the upload key's `android/`. The
unsigned APK is handed over under `android-nogms/unsigned/<run>-<attempt>/`, where the signing
identity reads objects by name only, and the signed APK goes under
`android-nogms/signed/<run>-<attempt>/`, where it can create objects but not list, replace or
delete them.
