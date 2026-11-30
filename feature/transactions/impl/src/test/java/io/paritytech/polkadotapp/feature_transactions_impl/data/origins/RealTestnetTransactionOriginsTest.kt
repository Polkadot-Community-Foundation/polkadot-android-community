package io.paritytech.polkadotapp.feature_transactions_impl.data.origins

import io.paritytech.polkadotapp.common.data.network.TestnetEnvironment
import io.paritytech.polkadotapp.feature_transactions_impl.BuildConfig
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assume.assumeTrue
import org.junit.Test

class RealTestnetTransactionOriginsTest {
    @Test
    fun `an empty funding mnemonic is refused`() {
        assertThrows(IllegalStateException::class.java) { fundingMnemonic("") }
        assertThrows(IllegalStateException::class.java) { fundingMnemonic("   ") }
    }

    @Test
    fun `the dev build type compiles no funding mnemonic, whatever the environment supplies`() {
        assumeTrue(BuildConfig.BUILD_TYPE == "dev")

        assertEquals("", BuildConfig.NIGHTLY_FUNDING_MNEMONIC)
    }

    @Test
    fun `a DEV build without a funding mnemonic refuses to fund`() {
        // The dev build type always compiles an empty value; other build types carry whatever the
        // environment supplies, so the case only applies where it is empty.
        assumeTrue(BuildConfig.NIGHTLY_FUNDING_MNEMONIC.isEmpty())

        val origins = RealTestnetTransactionOrigins(TestnetEnvironment.DEV)

        assertThrows(IllegalStateException::class.java) { origins.fundingOrigin() }
    }
}
