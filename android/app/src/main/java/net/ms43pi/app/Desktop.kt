package net.ms43pi.app

import androidx.activity.compose.LocalActivity
import android.content.pm.ActivityInfo
import android.content.res.Configuration
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView

@Composable
internal fun Desktop(garage: Garage, pi: Pi, mode: String, leave: () -> Unit) {
    val activity = LocalActivity.current
    val landscape = LocalConfiguration.current.orientation == Configuration.ORIENTATION_LANDSCAPE
    val flasher = mode == "flashing"
    val remote = garage.connection
    var attempt by remember { mutableIntStateOf(0) }
    var zoom by remember { mutableStateOf(false) }
    var pan by remember { mutableStateOf(false) }
    var typing by remember { mutableStateOf(false) }
    var control by remember { mutableStateOf(false) }
    var words by remember { mutableStateOf("") }
    var view by remember { mutableStateOf<RfbView?>(null) }
    val ready = pi.connected && pi.owner == mode && pi.ready && remote != null
    var state by remember(remote, ready, attempt) { mutableStateOf("loading") }
    val connected = ready && state == "connected"
    DisposableEffect(activity) {
        val old = activity?.requestedOrientation
        onDispose { if (old != null) activity.requestedOrientation = old }
    }
    BackHandler { if (typing) typing = false else leave() }
    LaunchedEffect(connected, zoom, pan) { if (connected) view?.viewport(zoom, pan) }
    Column(Modifier.fillMaxSize()) {
        Row(Modifier.fillMaxWidth().background(Panel).horizontalScroll(rememberScrollState()),
            verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = leave) { Text("‹ Back") }
            if (flasher) {
                if (pi.licence.staged) TextButton(onClick = { garage.action("fillPicker") }, enabled = connected) { Text("Fill picker") }
                TextButton(onClick = { garage.action("checkLicence") }, enabled = connected && !pi.licence.checking) {
                    Text(if (pi.licence.checking) "Checking…" else "Check")
                }
            }
            TextButton(onClick = {
                activity?.requestedOrientation = if (landscape) ActivityInfo.SCREEN_ORIENTATION_SENSOR_PORTRAIT
                    else ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
            }) { Text(if (landscape) "Portrait" else "Landscape") }
            TextButton(onClick = { zoom = !zoom; pan = zoom }, enabled = connected) { Text(if (zoom) "Fit" else "Zoom") }
            if (zoom) TextButton(onClick = { pan = !pan }, enabled = connected) { Text(if (pan) "Pan on" else "Pan off") }
            TextButton(onClick = { typing = !typing }, enabled = connected) { Text("Keyboard") }
        }
        if (pi.connected && pi.power.warn) PowerWarning()
        if (flasher && pi.licence.hint.isNotBlank()) {
            Detail(pi.licence.hint, color = Warn, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
        }
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (ready && state != "closed") key(remote, attempt) {
                AndroidView(
                    factory = { context -> RfbView(context, remote, mode) { state = it }.also { view = it } },
                    modifier = Modifier.fillMaxSize(),
                    onRelease = { it.release(); if (view === it) view = null }
                )
            }
            if (!connected) Column(Modifier.align(Alignment.Center).padding(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(12.dp)) {
                if (state != "closed" && (pi.connecting || pi.owner == mode)) CircularProgressIndicator(Modifier.size(28.dp))
                Detail(when {
                    !pi.connected -> pi.message
                    pi.owner != mode -> if (pi.message.startsWith("Desktop")) pi.message else "Desktop closed · ${pi.message}"
                    state == "closed" -> "The viewer lost its connection."
                    else -> "Opening ${if (flasher) "MS4X Flasher" else "MS43 Tuner"}…"
                })
                if (state == "closed" && ready) Primary("Reconnect viewer") { attempt++ }
            }
        }
        if (typing && connected) {
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), verticalAlignment = Alignment.CenterVertically) {
                FilterChip(control, { control = !control }, label = { Text("Ctrl") })
                for ((name, symbol) in listOf("Esc" to 0xff1b, "Tab" to 0xff09, "Enter" to 0xff0d,
                    "Backspace" to 0xff08, "Delete" to 0xffff, "←" to 0xff51, "↑" to 0xff52, "↓" to 0xff54, "→" to 0xff53)) {
                    TextButton(onClick = { view?.press(symbol, control); control = false }) { Text(name) }
                }
            }
            Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(words, { words = it.take(if (control) 1 else 256) }, singleLine = true,
                    modifier = Modifier.weight(1f), label = { Text(if (control) "Shortcut key" else "Text to type") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false))
                TextButton(onClick = {
                    if (control) view?.press(words.first().lowercaseChar().code, true) else view?.type(words)
                    words = ""; control = false
                }, enabled = words.isNotEmpty()) { Text("Type") }
            }
        } else if (!landscape) {
            Detail(if (pan && zoom) "Drag to pan. Turn Pan off to tap controls."
                else "Tap to click · Two-finger tap for right click · Back keeps the session open.",
                modifier = Modifier.padding(12.dp))
        }
    }
}
