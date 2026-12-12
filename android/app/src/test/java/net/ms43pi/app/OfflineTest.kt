package net.ms43pi.app

import org.json.JSONArray
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.security.SecureRandom

class OfflineTest {
    @Test fun qrAndManualEntryYieldSamePairingKey() {
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val display = secret.hex().uppercase().chunked(4).joinToString("-")
        val (name, parsed) = parseQr("MS43PI1|MS43Pi-0ABC432D|" + secret.hex().uppercase())
        assertEquals("MS43Pi-0ABC432D", name)
        assertArrayEquals(secret, parsed)
        assertArrayEquals(secret, display.codeBytes())
        assertArrayEquals(secret, display.replace("-", " ").codeBytes())
    }

    @Test fun invalidCodesAndUnrelatedQrAreRejected() {
        for (invalid in listOf("https://activation.ms4x.net/", "", "random|MS43Pi-00000000|",
                "MS43PI1|other|", "MS43PI2|MS43Pi-00000000|")) {
            assertThrows(IllegalArgumentException::class.java) { parseQr(invalid + "a".repeat(32)) }
        }
        for (invalid in listOf("", "01", "z".repeat(32), "a".repeat(33))) {
            assertThrows(IllegalArgumentException::class.java) { invalid.codeBytes() }
        }
    }

    @Test fun wireRefusesAnInvalidPiProofAndNeverSendsPairingKey() {
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val hello = "MS43PI".toByteArray() + byteArrayOf(1, 0) + ByteArray(64)
        val output = ByteArrayOutputStream()
        assertThrows(IOException::class.java) { Wire(ByteArrayInputStream(hello), output, secret) }
        assertEquals(64, output.size())
        assertFalse(output.toByteArray().hex().contains(secret.hex()))
    }

    @Test fun presetsOnlyUseAvailableChannels() {
        val rows = JSONArray(File("build/offlineAssets/channels.json").readText()).objects()
        val ids = rows.map { it.getString("id") }.toSet()
        assertEquals(96, ids.size)
        assertEquals(listOf("Engine","Fuel","Ignition","VANOS"), presets.keys.toList())
        for ((key, selection) in presets) {
            assertTrue(key, selection.isNotEmpty())
            assertTrue(key, ids.containsAll(selection))
            assertEquals(key, selection.size, selection.distinct().size)
        }
        assertEquals("Target AFR", Sensor("AFTARGET", "AFR", "", 0.0, 25.0, 1).label())
    }

    @Test fun staleOrDisconnectedSamplesCannotBeLive() {
        assertFalse(Pi(connected = true).live(4000))
        val online = Pi(connected = true, sampleTime = 1000)
        assertTrue(online.live(4000))
        assertFalse(online.live(4001))
        assertFalse(online.copy(connected = false).live(3000))
    }

    @Test fun aStagedLicenceIsNeverShownAsAccepted() {
        assertEquals("Ready to load", Licence(staged = true).label())
        assertEquals("Imported · unverified", Licence(state = "unverified").label())
        assertEquals("Licence rejected", Licence(state = "rejected").label())
        assertEquals("Activated", Licence(state = "activated").label())
    }
}
