package net.ms43pi.app

import android.os.SystemClock
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay
import java.util.Locale
import kotlin.math.max
import kotlin.math.min

private val shortNames = mapOf(
    "AFTARGET" to "Target AFR", "TCO" to "Coolant", "TOIL" to "Oil temperature",
    "VB" to "Battery", "VS" to "Speed", "N" to "Engine speed",
    "LAM1" to "Short trim · Bank 1", "LAM2" to "Short trim · Bank 2",
    "TIADFAC1" to "Long trim × · Bank 1", "TIADFAC2" to "Long trim × · Bank 2",
    "TIADADD1" to "Long trim + · Bank 1", "TIADADD2" to "Long trim + · Bank 2",
    "TIAVG" to "Injection time", "CAMAVIN" to "VANOS intake", "CAMAVEX" to "VANOS exhaust"
)
internal fun Sensor.label() = shortNames[id] ?: title
internal fun Sensor.format(value: Double?): String = if (value == null || !value.isFinite()) "—"
    else String.format(Locale.ROOT, "%.${if (id == "N" || id == "GEAR" || id == "ACTIVEVE") 0 else digits.coerceIn(0, 4)}f", value)

@Composable
internal fun DashboardScreen(garage: Garage, pi: Pi, setup: () -> Unit) {
    var preset by rememberSaveable { mutableStateOf("Engine") }
    val selections by garage.selections.collectAsStateWithLifecycle()
    val shown = selections.getValue(preset).map { garage.channels.getValue(it) }
    var editing by rememberSaveable { mutableStateOf(false) }
    var focused by rememberSaveable(preset) { mutableStateOf(shown.first().id) }
    val focus = shown.firstOrNull { it.id == focused } ?: shown.first()
    val now by produceState(SystemClock.elapsedRealtime()) {
        while (true) { delay(500); value = SystemClock.elapsedRealtime() }
    }
    val age = pi.age(now)
    val live = pi.live(now)
    val last = pi.history.lastOrNull()?.values.orEmpty()
    val state = when {
        live -> "Live"
        age != null -> "Stale · ${age / 1000}s ago"
        else -> "Unavailable"
    }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val cols = if (maxWidth > 900.dp) 4 else if (maxWidth > 600.dp) 3 else 2
        LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Title("Dashboard")
                        Detail(pi.message, if (live) Mint else Muted)
                    }
                    if (!pi.connected) Button(onClick = setup, shape = RoundedCornerShape(12.dp)) {
                        Text(if (pi.connecting) "Settings" else "Pair Pi")
                    }
                    else TextButton(onClick = { editing = true }) { Text("Edit channels") }
                }
            }
            item { Choices(presets.keys.toList(), preset) { preset = it } }
            item { Trace(focus, pi.history, state, live, now) }
            if (shown.any { it.id == "AFTARGET" }) item {
                Detail("Target AFR is the ECU command. Measured AFR is unavailable in this definition.", Warn)
            }
            for (row in shown.chunked(cols)) {
                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        for (sensor in row) {
                            Gauge(sensor, last[sensor.id], live, sensor.id == focus.id, Modifier.weight(1f)) {
                                focused = sensor.id
                            }
                        }
                        repeat(cols - row.size) { Spacer(Modifier.weight(1f)) }
                    }
                }
            }
            item {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    Detail("MS43X001 · ${shown.size} of ${garage.channels.size}", modifier = Modifier.weight(1f))
                    TextButton(onClick = { editing = true }) { Text("Edit channels") }
                }
            }
        }
    }
    if (editing) EditChannels(preset, garage.channels.values.toList(), shown.map { it.id },
        dismiss = { editing = false }) {
        garage.configure(preset, it)
        editing = false
    }
}

@Composable
private fun Gauge(sensor: Sensor, value: Double?, live: Boolean, focused: Boolean, modifier: Modifier, select: () -> Unit) {
    val fraction = if (value != null && sensor.high > sensor.low)
        ((value - sensor.low) / (sensor.high - sensor.low)).coerceIn(0.0, 1.0).toFloat() else 0f
    Column(modifier.clip(Shape).background(if (focused) Color(0xFF282321) else Panel).clickable(onClick = select)
        .padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(sensor.label(), color = if (focused) Orange else Muted, fontSize = 14.sp, lineHeight = 17.sp,
            fontWeight = FontWeight.Medium, minLines = if (sensor.label().length > 24) 2 else 1,
            maxLines = 3, overflow = TextOverflow.Ellipsis)
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            val text = sensor.format(value)
            Text(text, fontSize = if (text.length > 6) 22.sp else 28.sp,
                fontWeight = FontWeight.Bold, color = if (live && value != null) Bright else Muted, maxLines = 1)
            Text(sensor.unit, color = Muted, fontSize = 12.sp, modifier = Modifier.padding(bottom = 4.dp))
        }
        LinearProgressIndicator(progress = { fraction }, modifier = Modifier.fillMaxWidth().height(5.dp),
            trackColor = Line, color = if (live) if (focused) Orange else Mint else Muted,
            strokeCap = StrokeCap.Round, gapSize = 0.dp, drawStopIndicator = {})
        if (!live || value == null) {
            Text(if (value == null) "Unavailable" else "Stale", fontSize = 12.sp, color = if (value == null) Muted else Warn)
        }
    }
}

@Composable
private fun Trace(sensor: Sensor, history: List<Sample>, state: String, live: Boolean, now: Long) {
    val data = history.lastOrNull()?.values?.get(sensor.id)
    val color = if (live && data != null) Orange else Muted
    val end = if (live) now else history.lastOrNull()?.time ?: now
    val recent = history.filter { it.time >= end - 30000L }
    val extent = recent.mapNotNull { it.values[sensor.id] }
    val minV = extent.minOrNull() ?: sensor.low
    val maxV = extent.maxOrNull() ?: sensor.high
    val margin = max((maxV - minV)*.15, max(.01, (sensor.high - sensor.low) * .01))
    val low = minV - margin
    val high = maxV + margin
    Block {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(sensor.label(), Modifier.weight(1f), fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = Bright)
            Label(if (data == null) "Unavailable" else state, if (data == null) Muted else if (live) Mint else Warn)
        }
        Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(sensor.format(data), color = if (live) Bright else Muted,
                fontSize = 42.sp, lineHeight = 44.sp, fontWeight = FontWeight.Bold)
            Text(sensor.unit, color = Muted, modifier = Modifier.padding(bottom = 6.dp))
            Spacer(Modifier.weight(1f))
            Label("30 s")
        }
        Box(Modifier.fillMaxWidth().height(88.dp)) {
            Canvas(Modifier.fillMaxSize()) {
                for (i in 0..3) {
                    val y = i * size.height / 3
                    drawLine(Line, Offset(0f, y), Offset(size.width, y), 1.dp.toPx())
                }
                for (i in 1..5) {
                    val x = i * size.width / 6
                    drawLine(Line, Offset(x, 0f), Offset(x, size.height), .5.dp.toPx())
                }
                var prev: Sample? = null
                var startX = 0f
                var tail: Offset? = null
                val path = Path()
                fun segment() {
                    val stop = tail ?: return
                    drawPath(path, color, style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round))
                    path.lineTo(stop.x, size.height)
                    path.lineTo(startX, size.height)
                    path.close()
                    drawPath(path, brush = Brush.verticalGradient(listOf(color.copy(.28f), Color.Transparent)))
                    path.reset()
                    drawCircle(color, 2.5.dp.toPx(), stop)
                    tail = null
                }
                for (sample in recent) {
                    val value = sample.values[sensor.id]
                    if (value == null || sample.time - (prev?.time ?: sample.time) > 3000L) segment()
                    if (value != null) {
                        val x = size.width * (1f - (end - sample.time).coerceIn(0L, 30000L) / 30000f)
                        val y = size.height * ((high - value) / (high - low)).toFloat().coerceIn(0f, 1f)
                        if (tail == null) { startX = x; path.moveTo(x, y) } else path.lineTo(x, y)
                        tail = Offset(x, y)
                    }
                    prev = sample
                }
                segment()
            }
            if (extent.isEmpty()) Text("Waiting for ECU data", Modifier.align(Alignment.Center)
                .background(Panel).padding(10.dp, 3.dp), color = Muted, fontSize = 13.sp)
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            Detail("Min  ${sensor.format(extent.minOrNull())}")
            Detail("Max  ${sensor.format(extent.maxOrNull())}")
        }
    }
}

@Composable
private fun EditChannels(preset: String, all: List<Sensor>, current: List<String>, dismiss: () -> Unit, save: (List<String>) -> Unit) {
    var selected by remember { mutableStateOf(current) }
    var search by remember { mutableStateOf("") }
    Dialog(dismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(Modifier.fillMaxSize().background(Ink).safeDrawingPadding().padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text("$preset · ${selected.size} of ${all.size}", Modifier.weight(1f),
                    fontWeight = FontWeight.Bold, fontSize = 18.sp, color = Bright)
                TextButton(onClick = { selected = presets.getValue(preset) }) { Text("Reset") }
            }
            OutlinedTextField(search, { search = it }, label = { Text("Search channels") },
                singleLine = true, modifier = Modifier.fillMaxWidth())
            LazyColumn(Modifier.weight(1f)) {
                items(all.filter { "${it.id} ${it.title} ${it.label()}".contains(search.trim(), ignoreCase = true) },
                    key = { it.id }) { channel ->
                    val checked = channel.id in selected
                    Row(Modifier.fillMaxWidth().clickable {
                        selected = if (checked) selected - channel.id else selected + channel.id
                    }.padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                        Checkbox(checked, null)
                        Column {
                            Text(channel.title, color = Bright)
                            Detail("${channel.id}  ${channel.unit}")
                        }
                    }
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                TextButton(onClick = dismiss) { Text("Cancel") }
                Button(onClick = { save(selected) }, enabled = selected.isNotEmpty()) { Text("Save preset") }
            }
        }
    }
}
