package io.paritytech.polkadotapp.tools_integrity_impl.di

import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import io.paritytech.polkadotapp.tools_integrity_impl.data.RealGPIntegrityParamsInjector
import io.paritytech.polkadotapp.tools_integrity_impl.data.integrity.IntegrityParamsInjector
import io.paritytech.polkadotapp.tools_integrity_impl.data.integrity.KeyAttestationParamsInjector
import java.util.Optional
import javax.inject.Provider

@Module
@InstallIn(SingletonComponent::class)
object GPIntegrityModule {
    @Provides
    fun provideIntegrityParamsInjectors(
        keyAttestationOptIn: Optional<KeyAttestationOptIn>,
        playIntegrityInjector: Provider<RealGPIntegrityParamsInjector>,
        keyAttestationInjector: KeyAttestationParamsInjector,
    ): List<@JvmSuppressWildcards IntegrityParamsInjector> = selectAttestation(
        keyAttestationOptedIn = keyAttestationOptIn.isPresent,
        playIntegrity = { listOf(playIntegrityInjector.get(), keyAttestationInjector) },
        keyAttestation = { listOf(keyAttestationInjector) },
    )
}
