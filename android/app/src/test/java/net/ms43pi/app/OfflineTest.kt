package net.ms43pi.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.security.SecureRandom

class OfflineTest {
    @Test fun onlyFreshStationaryBenchReportsCanProposeAnotherSlot() {
        val pi = Pi(connected = true, mapSwitch = true, owner = "logger", sampleTime = 5000)
        val token = "A8DC04172B8AF176"
        val data = json("mode" to "bench", "slot" to 3, "token" to token, "changed" to false)
        val report = readMap(data, 5000)
        val change = report.change(pi, 6000, 2)!!
        assertEquals(3, change.options().getInt("expected"))
        assertEquals(2, change.options().getInt("slot"))
        assertEquals(token, change.options().getString("token"))
        assertTrue(change.options().getBoolean("confirm"))
        assertNull(report.change(pi, 6000, 3))
        assertNull(report.change(pi, 6000, 4))
        assertNull(report.change(pi.copy(sampleTime = 8000), 8000, 2))
        for (blocked in listOf(pi.copy(owner = "flashing"), pi.copy(owner = "tuning"),
            pi.copy(mapSwitch = false), pi.copy(sampleTime = null), pi.copy(connected = false),
            pi.copy(power = Power(low = true)), pi.copy(power = Power(secondsAgo = 2)))) {
            assertNull(report.change(blocked, 5100, 2))
        }
        for (mode in listOf("wheel", "pedal", "unknown", "unsupported", "other")) {
            val view = readMap(data.put("mode", mode), 5100)
            assertNull(view.change(pi, 5200, 2))
            assertEquals(if (mode == "wheel" || mode == "pedal") 3 else null, view.slot)
        }
        data.put("mode", "bench")
        for (bad in listOf("0", "0123456789abcdef", JSONObject.NULL, true)) {
            assertNull(readMap(data.put("token", bad), 5100).change(pi, 5200, 2))
        }
    }

    @Test fun mapSelectionNeedsAnExplicitVerifiedReplyAndNumericSlot() {
        val response = json("mode" to "bench", "slot" to 2, "changed" to true)
        assertTrue(readMap(response, 0).verified(2))
        assertFalse(readMap(response, 0).verified(3))
        assertFalse(readMap(response.put("changed", "true"), 0).verified(2))
        response.put("changed", true)
        assertFalse(readMap(response.put("mode", "wheel"), 0).verified(2))
        response.put("mode", "bench")
        for (bad in listOf("2", 2.4, 0, 4, JSONObject.NULL, true)) {
            assertNull(readMap(response.put("slot", bad), 0).slot)
        }
    }

    @Test fun scannedCodeBeforeAndroidBondOffersPairingThenSelectsTheRightPi() {
        val name = "MS43Pi-0ABC432D"
        val unrelated = Peer("MS43Pi-AAAAAAAA", "a")
        val target = Peer(name, "b")
        val before = pairingTarget(listOf(unrelated), name, "a")
        assertTrue(before.needsBond)
        assertNull(before.address)
        val after = pairingTarget(listOf(unrelated, target), name, "")
        assertFalse(after.needsBond)
        assertEquals("b", after.address)
    }

    @Test fun multipleMatchingNamesNeedAnExplicitSelectionAndStaleSelectionsAreCleared() {
        val name = "MS43Pi-0ABC432D"
        val peers = listOf(Peer(name, "a"), Peer(name, "b"))
        assertFalse(pairingTarget(peers, name, "").needsBond)
        assertNull(pairingTarget(peers, name, "").address)
        assertEquals("b", pairingTarget(peers, name, "b").address)
        assertNull(pairingTarget(peers, "", "missing").address)
        assertEquals("a", pairingTarget(peers.take(1), "", "").address)
        assertTrue(pairingTarget(emptyList(), "", "").needsBond)
    }

    @Test fun updateStatusAcceptsOnlyARealReleaseOrTheFactoryImage() {
        assertNull(readRelease(null))
        assertNull(readRelease(JSONObject("""{"version":"factory","trial":"false"}""")))
        assertNull(readRelease(JSONObject("""{"version":"abcd","trial":true}""")))
        assertEquals(Release("Factory image", false),
            readRelease(JSONObject("""{"version":"factory","trial":false}""")))
        val revision = "1234567890abcdef".repeat(3).take(40)
        assertEquals(Release("1234567890", true),
            readRelease(JSONObject().put("version", revision).put("trial", true)))
    }

    @Test fun powerWarningSurvivesBriefVoltageRecoveryAndOlderImages() {
        assertNull(readPower(null).low)
        assertFalse(readPower(JSONObject()).warn)
        assertFalse(readPower(JSONObject("""{"low":null,"lastLowSeconds":null}""")).warn)
        assertTrue(readPower(JSONObject("""{"low":true}""")).warn)
        assertTrue(readPower(JSONObject("""{"low":false,"lastLowSeconds":29}""")).warn)
        assertFalse(readPower(JSONObject("""{"low":false,"lastLowSeconds":30}""")).warn)
        assertFalse(readPower(JSONObject("""{"low":false,"lastLowSeconds":-1}""")).warn)
        assertNull(readPower(JSONObject()).limitMHz)
        assertEquals(900, readPower(JSONObject("""{"cpuLimitMHz":900}""")).limitMHz)
    }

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

    @Test fun wifiAddressDistinguishesWiredOnlyWaitingAndConnected() {
        val ssh = JSONObject().put("address", "192.0.2.1")
        assertNull(ssh.optional("wifiAddress"))
        assertEquals("", ssh.put("wifiAddress", "").optional("wifiAddress"))
        assertEquals("192.0.2.2", ssh.put("wifiAddress", "192.0.2.2").optional("wifiAddress"))
        assertEquals("192.0.2.1", ssh.getString("address"))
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
