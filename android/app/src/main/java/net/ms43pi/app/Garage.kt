package net.ms43pi.app

import android.annotation.SuppressLint
import android.app.Application
import android.bluetooth.BluetoothManager
import android.net.Uri
import android.os.SystemClock
import androidx.core.content.edit
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.atomic.AtomicBoolean

internal enum class Tab { Dashboard, Logs, Maps, Tuning, Flashing, Files, Settings }
internal val presets = linkedMapOf(
    "Engine" to listOf("N", "VS", "TCO", "TOIL", "VB"),
    "Fuel" to listOf("AFTARGET", "LAM1", "LAM2", "TIADFAC1", "TIADFAC2", "TIADADD1", "TIADADD2", "TIAVG"),
    "Ignition" to (1..6).flatMap { listOf("IGA$it", "IGAKNK$it") },
    "VANOS" to listOf("CAMAVIN", "CAMAVEX", "MAP", "ACTIVEVE")
)

internal data class Sensor(val id: String, val title: String, val unit: String, val low: Double, val high: Double, val digits: Int)
internal data class Sample(val time: Long, val values: Map<String, Double>)
internal data class Adapter(val key: String, val label: String)
internal data class Power(val low: Boolean? = null, val secondsAgo: Long? = null, val limitMHz: Int? = null) {
    val warn get() = low == true || (secondsAgo != null && secondsAgo in 0L..29L)
}

internal fun readPower(info: JSONObject?) = Power(
    low = info?.opt("low") as? Boolean,
    secondsAgo = info?.optLong("lastLowSeconds", -1L)?.takeIf { it >= 0L },
    limitMHz = info?.optInt("cpuLimitMHz", 0)?.takeIf { it > 0 }
)

internal data class Release(val label: String, val trial: Boolean)

internal fun readRelease(info: JSONObject?): Release? {
    val version = info?.opt("version") as? String ?: return null
    val trial = info.opt("trial") as? Boolean ?: return null
    return when {
        version == "factory" -> Release("Factory image", trial)
        version.matches(Regex("[a-f0-9]{40}")) -> Release(version.take(10), trial)
        else -> null
    }
}

internal data class Licence(val state: String = "awaiting", val id: String? = null,
                            val staged: Boolean = false, val available: Boolean = false,
                            val hint: String = "", val checking: Boolean = false)
internal data class Pi(
    val device: String = "", val connected: Boolean = false, val connecting: Boolean = false,
    val message: String = "Connect in Settings", val owner: String = "waiting",
    val ready: Boolean = false, val recording: Boolean = false, val activeFile: String? = null,
    val synced: Boolean = false, val free: Long = 0, val total: Long = 0, val warning: Boolean = false,
    val logError: String? = null, val uptime: Long = 0, val selected: String = "",
    val adapters: List<Adapter> = emptyList(), val licence: Licence = Licence(),
    val history: List<Sample> = emptyList(), val sampleTime: Long? = null,
    val wiredAddress: String = "", val wifiAddress: String? = null, val sshFingerprint: String = "",
    val power: Power = Power(),
    val mapSwitch: Boolean = false,
    val release: Release? = null,
    val sequence: Long = -1L
) {
    fun age(now: Long): Long? = sampleTime?.let { (now - it).coerceAtLeast(0) }
    fun live(now: Long) = connected && (age(now) ?: Long.MAX_VALUE) <= 3000L
}

internal fun JSONObject.optional(key: String) = if (isNull(key)) null else getString(key)
internal fun JSONArray.objects() = List(length()) { getJSONObject(it) }

internal class Garage(private val app: Application) : AndroidViewModel(app) {
    private val saved = Pairing(app)
    private val preferences = app.getSharedPreferences("gauges", 0)
    val channels = JSONArray(app.assets.open("channels.json").bufferedReader().use { it.readText() }).objects().map {
        Sensor(it.getString("id"), it.getString("title"), it.getString("unit"),
            it.getDouble("low"), it.getDouble("high"), it.getInt("digits"))
    }.associateBy { it.id }
    val selections = MutableStateFlow(presets.mapValues { (name, defaults) ->
        preferences.getString(name, null)?.split(',')?.filter { it in channels }?.ifEmpty { defaults } ?: defaults
    })
    private val _pi = MutableStateFlow(Pi())
    val pi = _pi.asStateFlow()
    val entries = MutableStateFlow<List<Entry>>(emptyList())
    val notice = MutableStateFlow("")
    val progress = MutableStateFlow("")
    val viewer = MutableStateFlow<String?>(null)
    private val _switching = MutableStateFlow(false)
    val switching = _switching.asStateFlow()
    val peers = MutableStateFlow<List<Peer>>(emptyList())
    val storedAddress = MutableStateFlow<String?>(null)
    private var reconnect: Job? = null
    private var listing: Job? = null
    private val transfer = AtomicBoolean()
    @Volatile var connection: Connection? = null
        private set

    fun configure(preset: String, selected: List<String>) {
        if (selected.isEmpty() || selected.any { it !in channels }) return
        selections.update { it + (preset to selected) }
        preferences.edit { putString(preset, selected.joinToString(",")) }
    }

    @SuppressLint("MissingPermission")
    fun refreshPeers() {
        peers.value = runCatching {
            app.getSystemService(BluetoothManager::class.java)?.adapter?.bondedDevices.orEmpty().map {
                Peer(it.name ?: "Bluetooth", it.address)
            }.sortedByDescending { it.name.startsWith("MS43Pi-") }
        }.getOrDefault(emptyList())
        val pair = saved.load()
        storedAddress.value = pair?.first
        if (reconnect == null && pair != null && !preferences.getBoolean("paused", false)) {
            connect(pair.first, pair.second, true)
        }
    }

    fun resume() { saved.load()?.let { connect(it.first, it.second, true) } }

    fun connect(address: String, code: ByteArray, remembered: Boolean = false) {
        disconnect(false)
        preferences.edit { putBoolean("paused", false) }
        val device = peers.value.find { it.address == address }?.name ?: "MS43 Pi"
        _pi.value = Pi(device = device, connecting = true, message = "Connecting…")
        reconnect = viewModelScope.launch(Dispatchers.IO) {
            var trusted = remembered
            var pause = 1500L
            while (isActive) {
                val remote = Connection(app)
                connection = remote
                try {
                    remote.open(address, code)
                    if (!isActive) break
                    if (!trusted) {
                        saved.save(address, code)
                        storedAddress.value = address
                        trusted = true
                    }
                    pause = 1500L
                    if (!isActive || connection !== remote) break
                    _pi.value = Pi(device = device, connected = true, message = "Reading Pi status…")
                    status(remote)
                    refresh()
                    var syncAttempts = 0
                    var nextSync = 0L
                    while (isActive) {
                        if (pi.value.owner != "flashing" && syncAttempts < 3 &&
                            SystemClock.elapsedRealtime() >= nextSync) {
                            val synced = runCatching {
                                remote.request("clock", json("epoch" to System.currentTimeMillis() / 1000L))
                                    .getBoolean("synced")
                            }.getOrDefault(false)
                            syncAttempts = if (synced) 3 else syncAttempts + 1
                            nextSync = SystemClock.elapsedRealtime() + 10_000L
                        }
                        delay(if (viewer.value != null || transfer.get()) 1400 else 300)
                        status(remote)
                    }
                } catch (e: Exception) {
                    if (!isActive || connection !== remote) break
                    val text = if (trusted) "Link lost · Reconnecting…" else
                        if (e is IOException && e.message?.contains("pairing") == true) "Check the pairing code."
                        else "Connection failed. Check Bluetooth and the pairing code."
                    _pi.update { it.copy(connected = false, connecting = trusted, recording = false, ready = false, message = text) }
                    if (!trusted) { notice.value = text; break }
                } finally {
                    remote.close()
                    if (connection === remote) connection = null
                }
                delay(pause)
                pause = (pause * 2).coerceAtMost(12000L)
            }
        }
    }

    fun disconnect(pause: Boolean = true) {
        if (pause) preferences.edit { putBoolean("paused", true) }
        reconnect?.cancel()
        reconnect = null
        listing?.cancel()
        connection?.close()
        connection = null
        viewer.value = null
        entries.value = emptyList()
        _pi.value = Pi()
    }

    fun forget() {
        disconnect()
        saved.clear()
        storedAddress.value = null
    }

    override fun onCleared() {
        connection?.close()
        super.onCleared()
    }

    private suspend fun status(remote: Connection) {
        val info = remote.request("status")
        if (connection !== remote) return
        val samples = info.getJSONObject("samples")
        val disk = info.getJSONObject("storage")
        val lic = info.getJSONObject("licence")
        val ssh = info.optJSONObject("ssh")
        val values = samples.getJSONObject("values")
        val now = SystemClock.elapsedRealtime()
        val seq = samples.getLong("sequence")
        val age = if (samples.isNull("age")) null else samples.getLong("age")
        val stamp = age?.let { now - it }
        _pi.update { old ->
            val series = if (stamp != null && seq != old.sequence) {
                (old.history.takeLast(149) + Sample(stamp,
                    values.keys().asSequence().filter { it in channels }.associateWith { values.getDouble(it) }))
            } else old.history
            old.copy(connected = true, connecting = false, owner = info.getString("owner"),
                message = info.getString("message"), ready = info.getBoolean("desktop"),
                recording = samples.getBoolean("recording"), activeFile = samples.optional("active"),
                synced = samples.getBoolean("synced"), logError = samples.optional("logError"),
                sequence = seq, history = series,
                sampleTime = if (seq == old.sequence) old.sampleTime else stamp,
                free = disk.getLong("free"), total = disk.getLong("total"),
                warning = disk.getBoolean("warning"), uptime = info.getLong("uptime"),
                selected = info.getString("selected"),
                power = readPower(info.optJSONObject("power")),
                mapSwitch = info.opt("mapSwitch") == true,
                release = readRelease(info.optJSONObject("release")),
                wiredAddress = ssh?.optString("address").orEmpty(),
                wifiAddress = ssh?.optional("wifiAddress"),
                sshFingerprint = ssh?.optString("fingerprint").orEmpty(),
                adapters = info.getJSONArray("adapters").objects().map { Adapter(it.getString("key"), it.getString("label")) },
                licence = Licence(lic.getString("state"), lic.optional("hardware"), lic.getBoolean("staged"),
                    lic.getBoolean("available"), lic.getString("hint"), lic.getBoolean("checking")))
        }
    }

    private fun report(e: Exception) {
        if (e !is CancellationException) notice.value = when (e) {
            is RemoteError, is IllegalArgumentException, is IllegalStateException, is IOException ->
                e.message?.take(160) ?: "Operation failed"
            else -> "Operation failed. Check the Pi connection."
        }
    }

    fun switchMap(remote: Connection, adapter: String, reading: MapReading, change: MapChange) {
        if (!_switching.compareAndSet(false, true)) return
        viewModelScope.launch {
            try {
                val latest = pi.value
                if (remote !== connection || latest.selected != adapter ||
                    reading.change(latest, SystemClock.elapsedRealtime(), change.target) != change) {
                    notice.value = "Map status changed. Check the active slot again."
                    return@launch
                }
                val reply = remote.request("selectMap", change.options())
                if (remote === connection) {
                    notice.value = if (readMap(reply, SystemClock.elapsedRealtime()).verified(change.target))
                        "Slot ${change.target} verified by the ECU."
                    else "Change unconfirmed. Check the active slot."
                }
            } catch (e: RemoteError) {
                report(e)
            } catch (e: Exception) {
                if (e !is CancellationException) notice.value = "Change unconfirmed. Check the active slot."
            } finally {
                _switching.value = false
            }
        }
    }

    fun refresh() {
        val remote = connection ?: return
        listing?.cancel()
        listing = viewModelScope.launch(Dispatchers.IO) {
            try {
                val files = Files(app, remote) {}
                val list = listOf("files", "reads", "logs").flatMap { files.list(it) }
                if (isActive && connection === remote) entries.value = list
            } catch (e: Exception) { report(e) }
        }
    }

    private fun perform(block: suspend (Connection) -> Unit) {
        val remote = connection
        if (remote == null || !pi.value.connected) {
            notice.value = "Connect the Pi in Settings first."
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            try { block(remote) } catch (e: Exception) { report(e) }
        }
    }

    fun transfer(uri: Uri, download: Entry? = null, licence: Boolean = false) = perform { remote ->
        if (!transfer.compareAndSet(false, true)) return@perform
        try {
            progress.value = "Preparing transfer…"
            val files = Files(app, remote) { progress.value = it }
            val hash = if (download != null) files.download(download, uri) else files.upload(uri, licence)
            notice.value = if (licence) "Staged. Use Settings → Load License in Flasher."
                else "SHA-256 verified · ${hash.take(12)}…"
            refresh()
        } finally {
            transfer.set(false)
            progress.value = ""
        }
    }

    fun open(mode: String, options: JSONObject = JSONObject()) = perform { remote ->
        remote.request("desktop", options.put("mode", mode))
        if (connection === remote) {
            status(remote)
            viewer.value = mode
        }
    }

    fun action(op: String, options: JSONObject = JSONObject()) = perform { remote ->
        remote.request(op, options)
        if (op == "shutdown") {
            // Only an explicit phone disconnect should pause automatic reconnection.
            notice.value = "Shutdown requested. The phone will reconnect when power returns."
        } else status(remote)
    }
}
