package net.ms43pi.app

import android.annotation.SuppressLint
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothSocket
import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.core.content.edit
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeout
import org.json.JSONObject
import java.io.IOException
import java.nio.ByteBuffer
import java.security.KeyStore
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

internal data class Peer(val name: String, val address: String)

internal data class PairingTarget(val address: String?, val needsBond: Boolean)

internal fun pairingTarget(eligible: List<Peer>, qrName: String, selected: String): PairingTarget {
    val matches = eligible.filter { qrName.isEmpty() || it.name == qrName }
    val target = matches.firstOrNull { it.address == selected } ?: matches.singleOrNull()
    return PairingTarget(target?.address, matches.isEmpty())
}

// The pairing key is encrypted with Android Keystore before persistence.
internal class Pairing(context: Context) {
    private val pref = context.getSharedPreferences("private-link", Context.MODE_PRIVATE)
    private val alias = "ms43pi.link.v1"

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build())
        }.generateKey()
    }

    private fun seal(binding: String, code: ByteArray): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key()) }
        c.updateAAD(binding.toByteArray())
        return Base64.encodeToString(c.iv + c.doFinal(code), Base64.NO_WRAP)
    }

    private fun open(binding: String, sealed: String): ByteArray {
        val bytes = Base64.decode(sealed, Base64.NO_WRAP)
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        c.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, bytes, 0, 12))
        c.updateAAD(binding.toByteArray())
        return c.doFinal(bytes, 12, bytes.size - 12)
    }

    // Android can revoke one-time camera access and stop the process while the
    // user is pairing in system settings. Only ciphertext goes into saved state.
    fun sealDraft(name: String, text: String): String? = runCatching {
        seal("pending:$name", text.codeBytes())
    }.getOrNull()

    fun openDraft(name: String, sealed: String): String? = runCatching {
        open("pending:$name", sealed).hex()
    }.getOrNull()

    fun save(address: String, code: ByteArray) {
        val sealed = seal(address, code)
        pref.edit { putString("address", address).putString("pair", sealed) }
    }

    fun load(): Pair<String, ByteArray>? = runCatching {
        val address = pref.getString("address", null) ?: return null
        address to open(address, pref.getString("pair", null) ?: return null)
    }.getOrNull()

    fun clear() { pref.edit { clear() } }
}

internal fun json(vararg entries: Pair<String, Any?>) = JSONObject().also { obj ->
    entries.forEach { (key, value) -> if (value != null) obj.put(key, value) }
}

internal class RemoteError(message: String) : IOException(message)

@SuppressLint("MissingPermission")
internal class Connection(private val context: Context) : DesktopLink {
    private val manager = context.getSystemService(BluetoothManager::class.java)
    private val jobs = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val requests = ConcurrentHashMap<Int, CompletableDeferred<JSONObject>>()
    private val nextId = AtomicInteger()
    private val writes = Channel<Pair<Int, ByteArray>>(64)
    @Volatile private var socket: BluetoothSocket? = null
    @Volatile private var closed = false
    @Volatile override var onVideo: ((Int, ByteArray) -> Unit)? = null

    suspend fun open(address: String, code: ByteArray) = withContext(Dispatchers.IO) {
        val radio = manager?.adapter ?: throw IOException("Bluetooth is unavailable.")
        if (!radio.isEnabled) throw IOException("Enable Bluetooth in Settings.")
        val s = radio.getRemoteDevice(address).createRfcommSocketToServiceRecord(UUID.fromString(SERVICE_UUID))
        socket = s
        if (closed) { s.close(); throw IOException("Disconnected") }
        val timer = jobs.launch { delay(18000); s.close() }
        val wire = try {
            radio.cancelDiscovery()
            s.connect()
            Wire(s.inputStream, s.outputStream, code)
        } finally { timer.cancel() }
        jobs.launch {
            try {
                for ((kind, data) in writes) wire.send(kind, data)
            } catch (_: Exception) { close() }
        }
        jobs.launch {
            try {
                while (!closed) {
                    val (kind, data) = wire.receive()
                    when (kind) {
                        CONTROL -> {
                            val obj = JSONObject(String(data, Charsets.UTF_8))
                            requests.remove(obj.getInt("id"))?.complete(obj)
                        }
                        VIDEO -> {
                            val tag = ByteBuffer.wrap(data).int
                            onVideo?.invoke(tag, data.copyOfRange(4, data.size))
                        }
                        else -> throw IOException("Unknown response")
                    }
                }
            } catch (_: Exception) {
                close()
            }
        }
        Unit
    }

    override suspend fun request(op: String, data: JSONObject): JSONObject {
        if (closed) throw IOException("Disconnected")
        val id = nextId.incrementAndGet()
        val future = CompletableDeferred<JSONObject>()
        requests[id] = future
        return try {
            val reply = withTimeout(25000) {
                writes.send(CONTROL to data.put("id", id).put("op", op).toString().toByteArray())
                future.await()
            }
            if (reply.has("error")) throw RemoteError(reply.getString("error"))
            reply.getJSONObject("result")
        } finally {
            requests.remove(id)
        }
    }

    override fun video(kind: Int, generation: Int, data: ByteArray) {
        val frame = ByteBuffer.allocate(4 + data.size).putInt(generation).put(data).array()
        // Never drop or reorder a fragment of the RFB byte stream.
        if (!writes.trySend(kind to frame).isSuccess) close()
    }

    fun close() {
        closed = true
        onVideo = null
        writes.close()
        runCatching { socket?.close() }
        requests.values.forEach { it.completeExceptionally(IOException("Bluetooth link lost")) }
        jobs.cancel()
    }
}
