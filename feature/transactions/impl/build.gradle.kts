import com.android.build.gradle.internal.cxx.configure.gradleLocalProperties

plugins {
    id("polkadotapp.android.library")
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "io.paritytech.polkadotapp.feature_transactions_impl"

    defaultConfig {
        val localProperties = gradleLocalProperties(rootDir, providers)
        // Optional on the devnet lane: its DEV and NIGHTLY builds top up through the faucet product
        // (DigitalDollarCardDetailsInteractor.topUpOpensFaucet), so they need no funding account compiled
        // in. Empty compiles, and RealTestnetTransactionOrigins refuses to fund from it.
        buildConfigString(
            "NIGHTLY_FUNDING_MNEMONIC",
            localProperties.readSecretOrDefault("NIGHTLY_FUNDING_MNEMONIC", "")
        )
    }

    buildTypes {
        // DEV builds are distributed publicly and top up through the faucet product, so they carry no
        // funding account, whatever the environment or local.properties supply.
        getByName("dev") {
            buildConfigString("NIGHTLY_FUNDING_MNEMONIC", "")
        }
    }
}

dependencies {
    api(project(":feature:transactions:api"))

    implementation(libs.hilt.android)
    implementation(libs.hilt.androidx.work)
    ksp(libs.hilt.android.compiler)
    ksp(libs.hilt.androidx.compiler)

    implementation(libs.androidx.work.runtime)

    implementation(project(":database"))
    implementation(project(":tools:remoteconfig:api"))

    implementation(libs.nova.substrate.sdk)

    testImplementation(project(":test-shared"))
    testImplementation(libs.mockk)
    testImplementation(libs.kotlinx.coroutines.test)
}
