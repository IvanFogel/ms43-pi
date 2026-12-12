package net.ms43pi.app

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.delay

@Composable
internal fun LibraryScreen(garage: Garage, pi: Pi, logs: Boolean) {
    val entries by garage.entries.collectAsStateWithLifecycle()
    val progress by garage.progress.collectAsStateWithLifecycle()
    val available = pi.connected && progress.isEmpty()
    var area by rememberSaveable { mutableStateOf(if (logs) "logs" else "files") }
    val files = entries.filter { it.area == area }
    var name by rememberSaveable { mutableStateOf<String?>(null) }
    var from by rememberSaveable { mutableStateOf("") }
    val upload = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) garage.transfer(uri)
    }
    val save = rememberLauncherForActivityResult(
        ActivityResultContracts.CreateDocument(if (logs) "text/csv" else "application/octet-stream")
    ) { uri ->
        val requested = name
        name = null
        if (uri != null && requested != null) garage.transfer(uri, Entry(from, requested, 0, 0))
    }
    LaunchedEffect(pi.connected, pi.activeFile, area) {
        if (pi.connected) {
            garage.refresh()
            if (logs && pi.activeFile != null) while (true) {
                delay(10000)
                garage.refresh()
            }
        }
    }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.weight(1f)) { Title(if (logs) "Recorded drives" else "Files") }
                TextButton(onClick = garage::refresh, enabled = available) { Text("Refresh") }
            }
        }
        if (!logs) item {
            Block {
                Label("Phone to Pi")
                Detail("Upload a 64 or 512 KiB BIN, or an XDF definition. Existing files are kept.")
                Primary("Upload BIN or XDF", available) { upload.launch(arrayOf("*/*")) }
            }
            Spacer(Modifier.height(10.dp))
            Choices(listOf("Calibrations", "ECU reads"), if (area == "files") "Calibrations" else "ECU reads") {
                area = if (it == "Calibrations") "files" else "reads"
            }
            Detail(if (area == "reads") "Save Flasher reads in the Reads folder on the Pi."
                else "Use the Files folder on the Pi for calibrations and definitions.")
        }
        if (logs) item {
            Detail("Each CSV contains elapsed time and all 96 channels. An active drive downloads as a snapshot.")
        }
        if (!pi.connected) item {
            Block { Detail("Connect a Pi in Settings to browse its storage.") }
        } else if (files.isEmpty()) item {
            Block { Detail(when (area) {
                "logs" -> "No drives yet. The Pi starts recording when it receives ECU samples."
                "files" -> "No calibrations or definitions on this Pi."
                else -> "No saved ECU reads."
            }) }
        }
        items(files, key = { it.name }) { entry ->
            val recording = logs && pi.activeFile == entry.name && pi.recording
            Block {
                Label(when {
                    recording -> "Recording"
                    logs -> "Drive"
                    else -> entry.name.substringAfterLast('.')
                }, if (recording) Mint else Orange)
                Text(entry.name, fontSize = 15.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold, color = Bright)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Column(Modifier.weight(1f)) {
                        if (logs) Text(timeLabel(entry.duration / 1000), fontFamily = Mono, color = Bright)
                        Detail(sizeLabel(entry.size))
                    }
                    TextButton(onClick = {
                        name = entry.name
                        from = entry.area
                        save.launch(entry.name)
                    }, enabled = available) { Text(if (logs) "Download CSV" else "Download") }
                }
            }
        }
        if (pi.connected) item {
            Detail("${sizeLabel(pi.free)} free on Pi · Transfers verified with SHA-256")
        }
    }
}
