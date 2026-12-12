package net.ms43pi.app

import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.IOException
import java.io.InputStream
import java.io.OutputStream
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

internal const val CONTROL = 0
internal const val VIDEO = 1
internal const val CREDIT = 2
internal const val SERVICE_UUID = "048ba55c-43f0-4461-a8bd-43e0a9c5e1b4"
private val magic = "MS43PI".toByteArray() + byteArrayOf(1, 0)
internal fun ByteArray.hex() = joinToString("") { "%02x".format(it) }
internal fun String.codeBytes(): ByteArray {
    val value = replace("-", "").filterNot { it.isWhitespace() }
    require(Regex("[0-9a-fA-F]{32}").matches(value)) { "Enter all 32 characters of the pairing code." }
    return ByteArray(16) { i -> value.substring(2*i, 2*i+2).toInt(16).toByte() }
}

internal fun parseQr(text: String): Pair<String, ByteArray> {
    val parts = text.split('|')
    require(parts.size == 3 && parts[0] == "MS43PI1" && parts[1].matches(Regex("MS43Pi-[A-F0-9]{8}"))) {
        "Scan the QR code shown by the MS43 Pi installer."
    }
    return parts[1] to parts[2].codeBytes()
}

internal class Wire(source: InputStream, sink: OutputStream, secret: ByteArray) {
    private val input = DataInputStream(source)
    private val output = DataOutputStream(sink)
    private var sent = 0L
    private var received = 0L
    private val writing: SecretKeySpec
    private val reading: SecretKeySpec

    init {
        val hello = read(40)
        if (!hello.copyOf(8).contentEquals(magic)) throw IOException("Unsupported Pi service")
        val client = ByteArray(32).also { SecureRandom().nextBytes(it) }
        fun proof(role: String) = Mac.getInstance("HmacSHA256").run {
            init(SecretKeySpec(secret, "HmacSHA256"))
            doFinal(role.toByteArray() + hello + client)
        }
        output.write(client + proof("phone"))
        output.flush()
        val proof = try { read(32) } catch (_: IOException) { throw IOException("Check the pairing code.") }
        if (!MessageDigest.isEqual(proof, proof("pi"))) throw IOException("Pi authentication failed")
        writing = SecretKeySpec(proof("phone>pi"), "AES")
        reading = SecretKeySpec(proof("pi>phone"), "AES")
    }

    private fun read(n: Int) = ByteArray(n).also { input.readFully(it) }

    private fun crypt(mode: Int, key: SecretKeySpec, seq: Long, length: Int, data: ByteArray): ByteArray {
        val nonce = ByteBuffer.allocate(12).putInt(0).putLong(seq).array()
        return Cipher.getInstance("AES/GCM/NoPadding").run {
            init(mode, key, GCMParameterSpec(128, nonce))
            updateAAD(ByteBuffer.allocate(4).putInt(length).array())
            doFinal(data)
        }
    }

    @Synchronized fun send(type: Int, bytes: ByteArray) {
        val length = bytes.size + 17
        require(length in 17..65536)
        val frame = crypt(Cipher.ENCRYPT_MODE, writing, sent++, length, byteArrayOf(type.toByte()) + bytes)
        output.writeInt(length)
        output.write(frame)
        output.flush()
    }

    fun receive(): Pair<Int, ByteArray> {
        val n = input.readInt()
        if (n !in 17..65536) throw IOException("Invalid Bluetooth frame")
        val bytes = crypt(Cipher.DECRYPT_MODE, reading, received++, n, read(n))
        return bytes.first().toInt() to bytes.copyOfRange(1, bytes.size)
    }
}
