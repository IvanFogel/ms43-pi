package net.ms43pi.app

import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import java.util.Locale

internal val Ink = Color(0xFF0C1015)
internal val Panel = Color(0xFF171E26)
internal val Line = Color(0xFF2C3742)
internal val Bright = Color(0xFFF2F6FB)
internal val Muted = Color(0xFFA8B5C4)
internal val Orange = Color(0xFFFF865C)
internal val Mint = Color(0xFF68E3BA)
internal val Warn = Color(0xFFFFCA72)
internal val Red = Color(0xFFFF8987)
internal val Mono = FontFamily.Monospace
internal val Shape = RoundedCornerShape(16.dp)

internal val bluetoothPermissions = if (Build.VERSION.SDK_INT >= 31) arrayOf(
    Manifest.permission.BLUETOOTH_CONNECT, Manifest.permission.BLUETOOTH_SCAN
) else emptyArray()

class MainActivity : ComponentActivity() {
    private val garage by viewModels<Garage>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(0xFF0C1015.toInt())
        )
        setContent { GarageTheme { GarageApp(garage) } }
    }

    override fun onResume() {
        super.onResume()
        if (bluetoothPermissions.all { checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }) {
            garage.refreshPeers()
        }
    }
}

@Composable
internal fun GarageTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(primary = Orange, onPrimary = Ink, secondary = Mint,
            background = Ink, onBackground = Bright, surface = Panel, onSurface = Bright,
            surfaceVariant = Line, onSurfaceVariant = Muted, outline = Muted, error = Red,
            secondaryContainer = Orange.copy(alpha = 0.19f), onSecondaryContainer = Orange),
        content = content
    )
}

@Composable
internal fun GarageApp(garage: Garage) {
    val pi by garage.pi.collectAsStateWithLifecycle()
    val note by garage.notice.collectAsStateWithLifecycle()
    val progress by garage.progress.collectAsStateWithLifecycle()
    val viewer by garage.viewer.collectAsStateWithLifecycle()
    var tab by rememberSaveable { mutableStateOf(Tab.Dashboard) }
    val screens = rememberSaveableStateHolder()
    val snack = remember { SnackbarHostState() }
    LaunchedEffect(note) {
        if (note.isNotEmpty()) {
            snack.showSnackbar(note, duration = SnackbarDuration.Short)
            garage.notice.compareAndSet(note, "")
        }
    }
    BackHandler(enabled = viewer == null && tab != Tab.Dashboard) { tab = Tab.Dashboard }
    Box(Modifier.fillMaxSize().background(Ink).safeDrawingPadding()) {
        val mode = viewer
        if (mode != null) {
            Desktop(garage, pi, mode) { garage.viewer.value = null }
        } else {
            Column(Modifier.fillMaxSize()) {
                Header(pi) { tab = Tab.Settings }
                if (progress.isNotEmpty()) {
                    LinearProgressIndicator(Modifier.fillMaxWidth(), color = Mint)
                    Text(progress, Modifier.padding(12.dp, 3.dp), color = Mint, fontSize = 13.sp, maxLines = 1,
                        overflow = TextOverflow.Ellipsis)
                }
                if (pi.connected && pi.power.warn) {
                    PowerWarning(Modifier.clickable { tab = Tab.Settings })
                }
                if (pi.connected && (pi.warning || pi.logError != null)) {
                    Text(pi.logError ?: "Storage low · ${sizeLabel(pi.free)} free. Save your drives.",
                        Modifier.fillMaxWidth().background(Warn.copy(.12f)).clickable { tab = Tab.Settings }
                            .padding(16.dp, 6.dp), color = Warn, fontSize = 14.sp)
                }
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    screens.SaveableStateProvider(tab.name) {
                        when (tab) {
                            Tab.Dashboard -> DashboardScreen(garage, pi) { tab = Tab.Settings }
                            Tab.Logs, Tab.Files -> LibraryScreen(garage, pi, tab == Tab.Logs)
                            Tab.Maps -> MapsScreen(garage, pi) { tab = Tab.Settings }
                            Tab.Tuning -> TuningScreen(garage, pi) { tab = Tab.Files }
                            Tab.Flashing -> FlashingScreen(garage, pi)
                            Tab.Settings -> SettingsScreen(garage, pi)
                        }
                    }
                }
                Navigation(tab) { tab = it }
            }
        }
        SnackbarHost(snack, modifier = Modifier.align(Alignment.BottomCenter).padding(10.dp, 12.dp))
    }
}

@Composable
internal fun PowerWarning(modifier: Modifier = Modifier) {
    Text("Low Pi supply voltage detected · Avoid ECU writes",
        modifier.fillMaxWidth().background(Red.copy(.14f)).padding(16.dp, 6.dp),
        color = Red, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
}

@Composable
private fun Header(pi: Pi, settings: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 54.dp).padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Canvas(Modifier.size(25.dp)) {
            val w = size.width
            for (i in 0..2) {
                val x = i * .30f * w
                drawLine(if (i == 0) Bright else Orange, Offset(x, .81f*w), Offset(x + .28f*w, .19f*w), .17f*w)
            }
        }
        Text("MS43 Pi", color = Bright, fontSize = 20.sp, fontWeight = FontWeight.Bold, letterSpacing = (-.5).sp)
        Spacer(Modifier.weight(1f))
        Row(Modifier.clip(CircleShape).clickable(onClick = settings).heightIn(min = 48.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
            val color = when { pi.connected -> Mint; pi.connecting -> Warn; else -> Muted }
            Box(Modifier.size(8.dp).background(color, CircleShape))
            Text(when {
                pi.connected -> if (pi.recording) "Recording" else "Connected"
                pi.connecting -> "Connecting"
                else -> "Offline"
            }, color = color, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
        }
    }
    HorizontalDivider(color = Line)
}

@Composable
private fun Navigation(tab: Tab, select: (Tab) -> Unit) {
    HorizontalDivider(color = Line)
    BoxWithConstraints(Modifier.fillMaxWidth().background(Color(0xFF11171E))) {
        val scale = LocalDensity.current.fontScale
        val perLine = if (maxWidth.value / scale >= 350) Tab.entries.size else 4
        val shortLabel = maxWidth.value / scale / perLine < 66
        val small = perLine == 4 || maxWidth > 580.dp
        Column {
            for (row in Tab.entries.chunked(perLine)) {
                Row(Modifier.fillMaxWidth()) {
                    for (item in row) {
                        val color = if (item == tab) Orange else Muted
                        Column(Modifier.weight(1f).selectable(item == tab, role = Role.Tab) { select(item) }
                            .heightIn(min = if (small) 48.dp else 66.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center) {
                            if (!small) {
                                NavIcon(item, color)
                                Spacer(Modifier.height(4.dp))
                            }
                            Text(if (item == Tab.Dashboard && shortLabel) "Dash" else item.name,
                                color = color, fontWeight = FontWeight.SemiBold,
                                fontSize = if (small) 13.sp else 11.sp, maxLines = 1)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun NavIcon(tab: Tab, color: Color) {
    Canvas(Modifier.size(23.dp)) {
        val s = size.width / 24f
        val stroke = Stroke(1.85f*s, cap = StrokeCap.Round)
        fun p(x: Int, y: Int) = Offset(s*x, s*y)
        fun line(x: Int, y: Int, ex: Int, ey: Int) = drawLine(color, p(x, y), p(ex, ey), stroke.width, StrokeCap.Round)
        when (tab) {
            Tab.Dashboard -> {
                drawArc(color, 146f, 248f, false, p(2, 3), Size(20*s, 20*s), style = stroke)
                line(12, 14, 17, 8)
                drawCircle(color, 2*s, p(12, 14))
                line(8, 20, 16, 20)
            }
            Tab.Logs -> {
                line(3, 5, 3, 20); line(3, 20, 22, 20)
                line(6, 14, 11, 8); line(11, 8, 15, 13); line(15, 13, 21, 4)
            }
            Tab.Maps -> {
                line(4, 17, 20, 17)
                for (x in listOf(4, 12, 20)) {
                    line(x, 17, x, 12)
                    drawCircle(color, 2.5f*s, p(x, 7), style = if (x == 12) androidx.compose.ui.graphics.drawscope.Fill else stroke)
                }
            }
            Tab.Tuning -> for ((x, y) in listOf(4 to 9, 12 to 15, 20 to 6)) {
                line(x, 3, x, y-3); line(x, y+3, x, 21)
                drawCircle(color, 2.5f*s, p(x, y), style = stroke)
            }
            Tab.Flashing -> {
                val bolt = Path().apply {
                    moveTo(14*s, 2*s); lineTo(4*s, 14*s); lineTo(11*s, 14*s)
                    lineTo(10*s, 22*s); lineTo(20*s, 10*s); lineTo(13*s, 10*s); close()
                }
                drawPath(bolt, color, style = stroke)
            }
            Tab.Files -> {
                val path = Path().apply {
                    moveTo(2*s, 5*s); lineTo(10*s, 5*s); lineTo(13*s, 8*s)
                    lineTo(22*s, 8*s); lineTo(22*s, 20*s); lineTo(2*s, 20*s); close()
                }
                drawPath(path, color, style = stroke); line(3, 11, 21, 11)
            }
            Tab.Settings -> {
                drawCircle(color, 7*s, p(12, 12), style = stroke)
                drawCircle(color, 2.5f*s, p(12, 12), style = stroke)
                for (i in 0..7) {
                    val angle = i * Math.PI / 4
                    val unit = Offset(kotlin.math.cos(angle).toFloat(), kotlin.math.sin(angle).toFloat())
                    drawLine(color, center + unit*(7*s), center + unit*(10*s), 2.8f*s)
                }
            }
        }
    }
}

@Composable
internal fun Title(text: String, description: String? = null) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(text, color = Bright, fontSize = 26.sp, lineHeight = 31.sp, fontWeight = FontWeight.Bold,
            letterSpacing = (-.6).sp)
        if (description != null) Detail(description)
    }
}

@Composable
internal fun Detail(text: String, color: Color = Muted, modifier: Modifier = Modifier) {
    Text(text, modifier, color = color, fontSize = 14.sp, lineHeight = 20.sp)
}

@Composable
internal fun Label(text: String, color: Color = Muted) {
    Text(text.uppercase(Locale.ROOT), color = color, fontWeight = FontWeight.Bold,
        fontSize = 11.sp, letterSpacing = 1.15.sp)
}

@Composable
internal fun Block(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth().clip(Shape).background(Panel).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(10.dp), content = content)
}

@Composable
internal fun Primary(label: String, enabled: Boolean = true, onClick: () -> Unit) {
    Button(onClick, Modifier.fillMaxWidth().heightIn(min = 50.dp), enabled = enabled, shape = RoundedCornerShape(12.dp)) {
        Text(label, fontWeight = FontWeight.Bold, fontSize = 15.sp)
    }
}

@Composable
internal fun Secondary(label: String, enabled: Boolean = true, onClick: () -> Unit) {
    OutlinedButton(onClick, Modifier.fillMaxWidth().heightIn(min = 48.dp), enabled = enabled, shape = RoundedCornerShape(12.dp)) {
        Text(label, fontWeight = FontWeight.SemiBold, fontSize = 14.sp)
    }
}

@Composable
internal fun Choices(labels: List<String>, current: String, choose: (String) -> Unit) {
    Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        for (label in labels) {
            FilterChip(selected = current == label, onClick = { choose(label) },
                shape = CircleShape, label = { Text(label, fontWeight = FontWeight.SemiBold) })
        }
    }
}

@Composable
internal fun Confirm(title: String, message: String, confirm: String, cancel: () -> Unit, accept: () -> Unit) {
    AlertDialog(onDismissRequest = cancel, title = { Text(title) }, text = { Text(message) },
        confirmButton = { TextButton(onClick = accept) { Text(confirm) } },
        dismissButton = { TextButton(onClick = cancel) { Text("Cancel") } })
}

internal fun sizeLabel(bytes: Long): String {
    val (unit, measure) = when {
        bytes >= 1L.shl(30) -> "GiB" to 1073741824.0
        bytes >= 1L.shl(20) -> "MiB" to 1048576.0
        bytes >= 1024 -> "KiB" to 1024.0
        else -> return "$bytes B"
    }
    return String.format(Locale.ROOT, "%.1f %s", bytes / measure, unit)
}

internal fun timeLabel(seconds: Long): String = String.format(Locale.ROOT, "%02d:%02d:%02d",
    seconds / 3600, seconds / 60 % 60, seconds % 60)
