package net.ms43pi.app

import android.os.SystemClock
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import org.json.JSONObject

internal data class MapChange(val expected: Int, val target: Int, val token: String) {
    fun options() = json("expected" to expected, "slot" to target, "token" to token, "confirm" to true)
}

internal data class MapReading(
    val mode: String, val slot: Int?, val detail: String, val time: Long,
    private val token: String?, private val changed: Boolean
) {
    fun fresh(now: Long) = now - time in 0L..2200L

    fun change(pi: Pi, now: Long, target: Int): MapChange? {
        if (mode != "bench" || slot == null || token == null || changed || !fresh(now) ||
            target !in 1..3 || slot == target || !pi.mapSwitch || !pi.live(now) ||
            pi.owner != "logger" || pi.power.warn) return null
        return MapChange(slot, target, token)
    }

    fun verified(target: Int) = changed && mode == "bench" && slot == target
}

internal fun readMap(data: JSONObject, time: Long): MapReading {
    val mode = data.opt("mode") as? String ?: "unknown"
    val slot = (data.opt("slot") as? Int)?.takeIf { it in 1..3 && mode in listOf("wheel", "pedal", "bench") }
    val token = (data.opt("token") as? String)?.takeIf {
        data.opt("changed") == false && it.matches(Regex("[0-9A-F]{16}"))
    }
    return MapReading(mode, slot, (data.opt("detail") as? String).orEmpty().take(180),
        time, token, data.opt("changed") == true)
}

@Composable
internal fun MapsScreen(garage: Garage, pi: Pi, settings: () -> Unit) {
    val remote = garage.connection
    val switching by garage.switching.collectAsStateWithLifecycle()
    var resumed by remember { mutableStateOf(false) }
    var now by remember { mutableLongStateOf(SystemClock.elapsedRealtime()) }
    var reading by remember(remote, pi.selected) { mutableStateOf<MapReading?>(null) }
    var pending by remember(remote, pi.selected) { mutableStateOf<MapChange?>(null) }
    var failure by remember(remote, pi.selected) { mutableStateOf("") }

    LifecycleResumeEffect(Unit) {
        now = SystemClock.elapsedRealtime()
        resumed = true
        onPauseOrDispose {
            resumed = false
            reading = null
            pending = null
        }
    }
    LaunchedEffect(resumed) {
        while (resumed && isActive) {
            now = SystemClock.elapsedRealtime()
            delay(200)
        }
    }
    val canRead = resumed && !switching && pi.mapSwitch && pi.owner == "logger" && pi.live(now)
    LaunchedEffect(remote, canRead, pi.selected) {
        reading = null
        failure = ""
        if (!canRead || remote == null) return@LaunchedEffect
        while (isActive && garage.connection === remote) {
            val started = SystemClock.elapsedRealtime()
            try {
                val result = remote.request("mapStatus")
                now = SystemClock.elapsedRealtime()
                reading = readMap(result, started).takeIf { it.fresh(now) }
                failure = ""
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                reading = null
                failure = (e as? RemoteError)?.message ?: "Unable to read the slot. Check the connection."
            }
            delay(if (reading?.slot == null) 1600 else 850)
        }
    }
    val active = reading?.takeIf { canRead && it.fresh(now) }
    val proposal = pending
    if (proposal != null && remote != null && active?.change(pi, now, proposal.target) == proposal) {
        Confirm("Use slot ${proposal.target}?",
            "This changes the active map from slot ${proposal.expected} to slot ${proposal.target} in RAM. Confirm only on an isolated bench with the engine stopped.",
            "Switch slot", { pending = null }) {
            pending = null
            reading = null
            garage.switchMap(remote, pi.selected, active, proposal)
        }
    } else if (proposal != null) {
        LaunchedEffect(proposal) { pending = null }
    }

    val description = when {
        !pi.connected -> "Connect to the Pi in Settings to see the active slot."
        !pi.mapSwitch -> "Install the matching Pi update to read map slots."
        switching -> "Waiting for the ECU to confirm the change…"
        pi.owner == "tuning" -> "Tuner has the cable. Check the slot in Live tuning or close Tuner to use Maps."
        pi.owner == "flashing" -> "Flasher has the cable. Close it before checking the active slot."
        pi.owner != "logger" || !pi.live(now) -> "Waiting for live ECU data. Check the adapter and ignition."
        failure.isNotBlank() -> failure
        active == null -> "Reading the active slot…"
        pi.power.warn && active.mode == "bench" -> "Wait for the Pi supply voltage to recover before switching."
        active.detail.isNotBlank() -> active.detail
        else -> "Could not verify the active slot."
    }
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Title("Map switch")
        Block {
            Label("Active map", if (active?.slot == null) Muted else Mint)
            Text(active?.slot?.let { "Slot $it" } ?: "Unknown", color = Bright,
                fontSize = 34.sp, lineHeight = 40.sp, fontWeight = FontWeight.Bold)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                for (n in 1..3) {
                    val selected = n == active?.slot
                    val choice = active?.change(pi, now, n)
                    val color = when { selected -> Mint; choice != null -> Orange; else -> Muted }
                    val shape = RoundedCornerShape(12.dp)
                    Column(Modifier.weight(1f).clip(shape).background(if (selected) Mint.copy(.12f) else Ink)
                        .border(1.dp, if (selected || choice != null) color else Line, shape)
                        .then(if (choice == null) Modifier else Modifier.clickable(role = Role.Button,
                            onClickLabel = "Review slot $n") { pending = choice })
                        .heightIn(min = 88.dp).padding(5.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.Center) {
                        Text("$n", color = color, fontSize = 24.sp, fontWeight = FontWeight.Bold, fontFamily = Mono)
                        Text(when { selected -> "Active"; choice != null -> "Select"; else -> "Slot $n" },
                            color = color, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
            Detail(description, if (active?.mode == "bench" || failure.isNotEmpty()) Warn else Muted)
            if (!pi.connected) Primary("Open Settings", onClick = settings)
            if (pi.connected && pi.owner in listOf("tuning", "flashing")) {
                Secondary(if (pi.owner == "tuning") "Return to Tuner" else "Return to Flasher") {
                    garage.open(pi.owner)
                }
            }
        }
        Block {
            Label(when (active?.mode) {
                "wheel" -> "Steering-wheel controls"
                "pedal" -> "Pedal controls"
                "bench" -> "Isolated bench only"
                else -> "Three-slot firmware"
            })
            Detail(when (active?.mode) {
                "bench" -> "Select a different slot and confirm. The ECU checks the stopped engine, menu and live edits. Slot changes leave flash untouched."
                "wheel", "pedal" -> "This screen follows the slot confirmed by the ECU. A menu preview does not change the active map."
                else -> "Requires MS43X001 firmware 0.4 with three slots. Standard single-map builds have no active slot to display."
            })
        }
    }
}
