# PCF changes on top of upstream

The `production` branch is an upstream release tag of
[paritytech/polkadot-android-community](https://github.com/paritytech/polkadot-android-community)
plus the changes listed here. Upstream base: `v1.0.0-1120`.

On every upstream sync, keep each change below unless its "Retire when" condition holds, and
re-run its check against the new tag to see whether upstream still needs it. `TAG` is the
upstream tag being merged.

## Deployment

These stay for as long as PCF builds this app.

| Change | Files |
|---|---|
| Production build lane: PCF application id, signing, private artifact bucket | `.github/workflows/build-production.yml`, `app/build.gradle.kts` |
| Upstream publishing workflows reduced to manual dispatch | `.github/workflows/firebase_debug_distribution.yml`, `firebase_release_distribution.yml`, `nightly_release.yaml`, `genesis_hash_monitor.yml` |
| PR checks fall back to PCF variables and secrets | `.github/workflows/pr.yml`, `.github/workflows/detekt.yaml` |
| Crashlytics, Firebase Sessions, Analytics and WebView metrics off on release builds | `app/src/release/AndroidManifest.xml` |
| Upstream wording that the app is a prototype or not production ready removed from the docs | `README.md`, `.github/CI.md` |

## Feature switches

### No web App Links while Browse is off

- **File:** `app/src/main/AndroidManifest.xml`
- **Change:** the `https` intent filter for `dot.li`, `paseo.li`, `test.li` and their subdomains is
  removed for every build type, so those links open in the browser. Release builds ship without
  Browse and refuse every product except the built-in funding ones, so other product links ended
  on an error in the app. `polkadotapp://` links are unchanged.
- **Upstream still claims them if:** `git show TAG:app/src/main/AndroidManifest.xml | grep -c 'android:host="\*\.dot\.li"'`
  prints `1`.
- **Retire when:** release builds ship Browse.

### Linked devices on in release builds

- **File:** `common/src/main/java/io/paritytech/polkadotapp/common/utils/FeatureFlags.kt`
- **Change:** `LINKED_DEVICES` is on in every build type. Upstream ties it to `SAFETY_MODE`,
  which turns it off in release and safetynet builds. It shows Linked devices in Settings,
  accepts `polkadotapp://pair` deep links and QR codes and watches SSO events. Device sync, with
  file sync between the user's own devices, runs only with a paired Polkadot Desktop. Pairing
  gives the paired host the account's chat private key and root entropy source; both are derived
  from the recovery phrase, so unlinking does not revoke them.
- **Upstream still off if:** `git show TAG:common/src/main/java/io/paritytech/polkadotapp/common/utils/FeatureFlags.kt | grep -cE 'LINKED_DEVICES\s*->\s*true'`
  prints `0`.
- **Retire when:** upstream turns it on in release builds, or PCF ships release builds without it.

## App fixes

### Cross-chain deposits emitted as `Deposited`

- **Origin:** `57dd1714`
- **File:** `feature/balances/impl/.../assets/AssetsTokenEventDetector.kt`
- **Problem:** current Asset Hub and People runtimes settle incoming XCM teleports and reserve
  transfers with `Deposited`, not `Issued`. Without the fix, Get CASH funding reports
  "No deposits detected".
- **Upstream still affected if:**
  `git show TAG:feature/balances/impl/src/main/java/io/paritytech/polkadotapp/feature_balances_impl/data/type/assets/AssetsTokenEventDetector.kt | grep -c '"Deposited"'`
  prints `0`.
- **Retire when:** upstream matches `Deposited`.

### Swap always reserves the input asset's existential deposit

- **Origin:** `b890fa14`
- **File:** `feature/swap/impl/.../AssetInAdditionalSwapDeductionUseCase.kt`
- **Problem:** AssetConversion withdraws the input with `Preservation::Preserve`. When a
  sufficient output asset exists, upstream sizes the swap to the full balance. The extrinsic
  then fails with `Token::NotExpendable`, and Get CASH auto-convert retries forever.
- **Upstream still affected if:** `git show TAG:<file> | grep -c assetOutCanProvideSufficiency`
  is non-zero.
- **Retire when:** upstream always keeps the existential deposit of the input asset.

### Gateway URL with a trailing slash

- **Origin:** `c517e467`
- **File:** `tools/ipfs/impl/.../RealIpfsContentLookup.kt`
- **Problem:** the Remote Config `ipfs_gateway_url` ends in `/`, which iOS needs. Android
  concatenates the URL and the CID, producing `/ipfs//<cid>`.
- **Upstream still affected if:** `git show TAG:<file> | grep -c "trimEnd('/')"` prints `0`.
- **Retire when:** upstream normalises the URL, or the gateway URL is set per platform without
  the slash.

### `sr25519-vrf` dependency graph pinned

- **Origin:** `b2e2cdbb`
- **File:** `bindings/sr25519-vrf/rust/Cargo.lock`, plus its removal from `.gitignore`
- **Problem:** without a lockfile the Rust binding resolves dependencies freshly on every build.
- **Upstream still affected if:** `git cat-file -e TAG:bindings/sr25519-vrf/rust/Cargo.lock`
  fails.
- **Retire when:** upstream commits the lockfile.

### Versioned transaction extensions

- **Origin:** `50b1f8e8`
- **Files:**
  - `feature/transactions/impl/.../DefaultExtrinsicVersionProvider.kt`
  - `feature/transactions/impl/.../extensions/RealTxPayloadExtensionsResolver.kt`
  - `feature/products/impl/.../signTransaction/SignPayloadJsonInteractor.kt`
  - their tests, `RealDefaultExtrinsicVersionProviderTest.kt` and `RealTxPayloadExtensionsResolverTest.kt`
- **Problem:** runtimes with versioned transaction extensions keep `VerifySignature` out of
  pipeline 0. A product request with `txExtVersion` 0, or a legacy v5 `signPayload` request, is
  then built as a general transaction at version 0 and loses its signature. The Remote Config
  `transaction_extension_versions` value must also match the runtime exactly: a version the
  runtime does not declare yet makes every unsigned general transaction fail.
- **Upstream still affected if:**
  `git show TAG:feature/transactions/impl/src/main/java/io/paritytech/polkadotapp/feature_transactions_impl/data/extensions/RealTxPayloadExtensionsResolver.kt | grep -cF 'is ExtrinsicVersion.V5 -> ExtrinsicVersion.V5(extensionVersion)'`
  is non-zero.
- **Retire when:** upstream builds a signed request for a pipeline without `VerifySignature` as
  v4, and falls back to a declared extension version.

## Verifying a sync

The fork changes before the sync are `git diff OLD_TAG origin/production`; after it,
`git diff TAG HEAD`. Every file in the first list must still appear in the second, with its
changes intact, unless this file says it was retired. When an entry's check shows upstream no
longer needs it, drop the change and remove the entry in the same PR.
