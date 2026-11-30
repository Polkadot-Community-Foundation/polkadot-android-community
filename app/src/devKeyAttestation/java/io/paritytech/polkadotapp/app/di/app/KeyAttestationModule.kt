package io.paritytech.polkadotapp.app.di.app

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import io.paritytech.polkadotapp.tools_integrity_impl.di.KeyAttestationOptIn

/**
 * Compiled only into dev builds made with DEV_KEY_ATTESTATION=true (see app/build.gradle.kts).
 * Those builds are installed outside Play, so gp attests with key attestation like vanilla does.
 */
@Module
@InstallIn(SingletonComponent::class)
object KeyAttestationModule {
    @Provides
    fun provideKeyAttestationOptIn(): KeyAttestationOptIn = KeyAttestationOptIn
}
