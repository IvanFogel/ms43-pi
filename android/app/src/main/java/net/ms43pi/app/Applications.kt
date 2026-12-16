package net.ms43pi.app

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import androidx.core.net.toUri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import org.json.JSONObject

private val pages = listOf(
    Triple("tune", "Tune", "Edit maps, curves, switches and 3D surfaces. Review changes and save a BIN."),
    Triple("compare", "Compare", "Inspect changed cells and byte differences against a second BIN."),
    Triple("sensors", "Live sensors", "Browse, graph and pin channels in Tuner."),
    Triple("live", "Live tuning", "Open RAM overlay controls for compatible firmware."),
    Triple("performance", "Performance", "View measurements and compare recorded runs."),
    Triple("fun", "Fun", "Open the feature settings built into MS43 Tuner.")
)

@Composable
internal fun TuningScreen(garage: Garage, pi: Pi, files: () -> Unit) {
    val entries by garage.entries.collectAsStateWithLifecycle()
    val bins = entries.filter { it.name.endsWith(".bin", true) && it.size == 524288L }
    val definitions = entries.filter { it.name.endsWith(".xdf", true) }
    var bin by remember(pi.device) { mutableStateOf<Entry?>(null) }
    var xdf by remember(pi.device) { mutableStateOf<Entry?>(null) }
    var other by remember(pi.device) { mutableStateOf<Entry?>(null) }
    var page by rememberSaveable { mutableStateOf("tune") }
    var pending by remember { mutableStateOf<JSONObject?>(null) }
    val running = pi.connected && pi.owner == "tuning"
    val busy = pi.connected && pi.owner == "flashing"
    val active = pages.first { it.first == page }
    LaunchedEffect(pi.connected) { if (pi.connected) garage.refresh() }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Title("MS43 Tuner", "By raph559 · Bench tested only · Use at your own risk.") }
        if (running) item {
            Block {
                Label("Session open", Mint)
                Detail(pi.message)
                Primary("Resume Tuner") { garage.open("tuning") }
            }
        }
        if (busy) item {
            Detail("Close Flasher in its desktop to release the adapter.", Warn)
            Secondary("Return to Flasher") { garage.open("flashing") }
        }
        item {
            Block {
                Label("Workspace")
                for (pair in pages.chunked(2)) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        for ((id, title) in pair) {
                            FilterChip(selected = page == id, onClick = { page = id }, modifier = Modifier.weight(1f)
                                .heightIn(min = 45.dp), label = { Text(title, fontSize = 14.sp) })
                        }
                    }
                }
                Detail(active.third)
                if (page == "tune" || page == "live") Detail("For three slots, use the XDF generated with your BIN.")
                if (page == "live" || page == "fun") Detail("Review firmware compatibility in Tuner before making changes.", Warn)
            }
        }
        if (page in listOf("tune", "compare", "live", "fun")) item {
            Block {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(Modifier.weight(1f)) { Label("Optional files") }
                    TextButton(onClick = files) { Text("Go to Files") }
                }
                FileChoice("Calibration · 512 KiB BIN", bin, bins) {
                    bin = it
                    if (bin == null) xdf = null
                    if (bin == other) other = null
                }
                FileChoice("Definition · XDF", xdf, definitions, bin != null) { xdf = it }
                if (page == "compare") {
                    FileChoice("Comparison BIN", other, bins.filter { it != bin }) { other = it }
                }
                Detail("Leave blank to choose inside Tuner.")
            }
        }
        item {
            Primary("Open ${active.second}", pi.connected && !busy) {
                val options = json("page" to page)
                if (page in listOf("tune", "compare", "live", "fun")) {
                    bin?.let { options.put("bin", it.ref()) }
                    xdf?.let { options.put("xdf", it.ref()) }
                    if (page == "compare") other?.let { options.put("compare", it.ref()) }
                }
                if (running) garage.open("tuning", options) else pending = options
            }
            Spacer(Modifier.height(8.dp))
            Detail(if (!pi.connected) "Connect your Pi in Settings first."
                else "Opening a workspace leaves all edits and saves under your control in Tuner.")
        }
    }
    pending?.let { command ->
        Confirm("Open MS43 Tuner?", "$BENCH_WARNING\n\nThe Pi will finish the current log and give Tuner the USB adapter. Logging resumes when Tuner receives samples. Close Tuner in its desktop to return to the standalone logger.",
            "Open Tuner", { pending = null }) {
            pending = null
            garage.open("tuning", command)
        }
    }
}

@Composable
private fun FileChoice(label: String, selected: Entry?, options: List<Entry>, enabled: Boolean = true, choose: (Entry?) -> Unit) {
    var choosing by remember { mutableStateOf(false) }
    Column(Modifier.fillMaxWidth().clickable(enabled) { choosing = true }.padding(vertical = 5.dp)) {
        Detail(label)
        Text(selected?.name ?: "Choose file  ›", color = if (enabled) Orange else Muted, fontWeight = FontWeight.Medium)
    }
    if (choosing) AlertDialog(
        onDismissRequest = { choosing = false }, title = { Text(label) },
        confirmButton = { TextButton(onClick = { choosing = false }) { Text("Cancel") } },
        dismissButton = { TextButton(onClick = { choose(null); choosing = false }) { Text("Clear") } },
        text = {
            LazyColumn(Modifier.heightIn(max = 360.dp)) {
                if (options.isEmpty()) item { Detail("Use Files to upload a compatible file.") }
                items(options) { entry ->
                    Column(Modifier.fillMaxWidth().clickable { choose(entry); choosing = false }.padding(vertical = 12.dp)) {
                        Text(entry.name, color = Bright)
                        Detail("${entry.area} · ${sizeLabel(entry.size)}")
                    }
                }
            }
        })
}

internal fun Licence.label() = when (state) {
    "activated" -> "Activated"
    "rejected" -> "Licence rejected"
    "unverified" -> "Imported · unverified"
    else -> if (staged) "Ready to load" else "Awaiting activation"
}

@Composable
internal fun FlashingScreen(garage: Garage, pi: Pi) {
    val context = LocalContext.current
    val licence = pi.licence
    val progress by garage.progress.collectAsStateWithLifecycle()
    val hasTool = pi.connected && licence.available
    val active = pi.connected && licence.state == "activated"
    val running = pi.connected && pi.owner == "flashing"
    val busy = pi.connected && pi.owner == "tuning"
    var confirm by remember { mutableStateOf(false) }
    val importer = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) garage.transfer(uri, licence = true)
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Title("MS4X Flasher") }
        item { Detail(BENCH_WARNING, Warn) }
        if (busy) item {
            Detail("Close Tuner in its desktop to release the adapter.", Warn)
            Secondary("Return to Tuner") { garage.open("tuning") }
        }
        item {
            Block {
                Text(when {
                    !pi.connected -> "Connect the Pi"
                    !hasTool -> "Flasher unavailable"
                    active -> "Licence verified"
                    else -> "Activation required"
                }, color = Bright, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                if (!pi.connected) Detail("Connect in Settings to check this Pi’s licence.")
                else if (!hasTool) Detail("Prepare an SD-Card with the official Flasher package to use this tab.")
                else {
                    Label("Status")
                    Text(if (licence.checking) "Checking Flasher…" else licence.label(),
                        color = if (active) Mint else Warn, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                    if (licence.hint.isNotBlank()) Detail(licence.hint)
                }
                Primary(when {
                    running -> "Resume Flasher"
                    active -> "Open MS4X Flasher"
                    else -> "Open activation in Flasher"
                }, hasTool && !busy) {
                    if (running) garage.open("flashing") else confirm = true
                }
                if (running) Secondary("Check licence status", pi.ready && !licence.checking) { garage.action("checkLicence") }
            }
        }
        if (!active && (!pi.connected || hasTool)) item {
            Block {
                Label("Hardware ID")
                val id = if (pi.connected) licence.id else null
                if (id == null) Detail("Open Flasher and tap Identify with the ECU connected. When the activation prompt appears, tap Check. If this field stays blank, use the ID shown in Flasher.")
                else SelectionContainer { Text(id, fontFamily = Mono, color = Bright) }
                Secondary("Copy hardware ID", id != null) {
                    if (id != null) {
                        context.getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("MS4X Hardware ID", id))
                        garage.notice.value = "Hardware ID copied"
                    }
                }
                Secondary("Generate licence ↗") {
                    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, "https://activation.ms4x.net/".toUri())) }
                        .onFailure { garage.notice.value = "Open https://activation.ms4x.net/ in a browser." }
                }
                Detail("Only the activation website needs internet on your phone.")
                Primary("Import licence.lic", hasTool && progress.isEmpty()) { importer.launch(arrayOf("*/*")) }
                Detail("In Flasher, select Settings → Load License. Tap Fill picker, check the path and confirm with Select or Open. Close and reopen Flasher, tap Identify, then Check to verify the licence.")
            }
        }
        item {
            Detail("The Pi keeps Flasher open if Bluetooth disconnects. Close Flasher in the desktop to return the USB adapter to the logger.")
        }
    }
    if (confirm) Confirm("Open Flasher?", "Logging will stop while Flasher owns the USB adapter. Keep the Pi powered until Flasher has finished. Opening it does not start a read or write.",
        "Open Flasher", { confirm = false }) {
        confirm = false
        garage.open("flashing")
    }
}
