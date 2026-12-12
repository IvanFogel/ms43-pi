package net.ms43pi.app

import android.Manifest
import android.bluetooth.BluetoothManager
import android.content.Intent
import android.content.pm.PackageManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

@Composable
internal fun SettingsScreen(garage: Garage, pi: Pi) {
    val context = LocalContext.current
    val peers by garage.peers.collectAsStateWithLifecycle()
    val address by garage.storedAddress.collectAsStateWithLifecycle()
    val progress by garage.progress.collectAsStateWithLifecycle()
    val desktop = pi.owner in listOf("tuning", "flashing")
    var shutdown by remember { mutableStateOf(false) }
    var forget by remember { mutableStateOf(false) }
    var adapter by remember { mutableStateOf<Adapter?>(null) }
    var selected by remember { mutableStateOf("") }
    var code by remember { mutableStateOf("") }
    var qrName by remember { mutableStateOf("") }
    var granted by remember {
        mutableStateOf(bluetoothPermissions.all { context.checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED })
    }
    val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) {
        granted = bluetoothPermissions.all { key -> it[key] == true }
        if (granted) garage.refreshPeers() else garage.notice.value = "Nearby devices permission is required for Bluetooth."
    }
    val scan = rememberLauncherForActivityResult(ScanContract()) { scan ->
        scan.contents?.let { result ->
            runCatching { parseQr(result) }.onSuccess { (name, bytes) ->
                qrName = name
                code = bytes.hex()
                selected = peers.singleOrNull { it.name == name }?.address.orEmpty()
            }.onFailure { garage.notice.value = "This is not an MS43 Pi pairing code." }
        }
    }
    val scanOptions = remember {
        ScanOptions().setDesiredBarcodeFormats(ScanOptions.QR_CODE).setBeepEnabled(false)
            .setOrientationLocked(false).setPrompt("Scan your MS43 Pi installer QR")
    }
    // ZXing otherwise reports a denied permission as a camera malfunction.
    val camera = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { allowed ->
        if (allowed) scan.launch(scanOptions)
        else garage.notice.value = "Camera skipped. Enter the installer code below."
    }
    val eligible = peers.filter { it.name.startsWith("MS43Pi-") || it.address == address }
    LaunchedEffect(peers, qrName) {
        if (selected.isEmpty()) {
            selected = if (qrName.isEmpty()) eligible.singleOrNull()?.address.orEmpty()
            else peers.singleOrNull { it.name == qrName }?.address.orEmpty()
        }
    }
    LaunchedEffect(pi.connected) { if (pi.connected) { code = ""; qrName = "" } }
    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item { Title("Settings") }
        item {
            Block {
                Label("Bluetooth", if (pi.connected) Mint else Muted)
                Text(pi.device.ifEmpty { "Pair a Pi" }, color = Bright, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                if (pi.connected || pi.connecting) {
                    Detail(if (pi.connected) "Authenticated · ${pi.message}" else pi.message)
                    Secondary(if (pi.connected) "Disconnect phone" else "Stop reconnecting", progress.isEmpty()) {
                        garage.disconnect()
                    }
                    Detail("The Pi keeps working when the phone disconnects.")
                } else if (context.getSystemService(BluetoothManager::class.java)?.adapter == null) {
                    Detail("Bluetooth Classic is unavailable on this device.", Warn)
                } else if (!granted) {
                    Detail("Allow Nearby devices to connect to the Pi over Bluetooth Classic.")
                    Primary("Allow Bluetooth") { permission.launch(bluetoothPermissions) }
                } else {
                    if (address != null) {
                        Primary("Reconnect to saved Pi") { garage.resume() }
                    }
                    Detail("Pair in Android’s Bluetooth settings within three minutes of Pi startup. Choose the name shown by the installer.")
                    Secondary("Open Bluetooth settings") {
                        runCatching { context.startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS)) }
                            .onFailure { garage.notice.value = "Open Bluetooth in your phone settings." }
                    }
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.weight(1f)) { Label("Paired devices") }
                        TextButton(onClick = garage::refreshPeers) { Text("Refresh") }
                    }
                    if (eligible.isEmpty()) Detail("No paired MS43 Pi found.")
                    for (peer in eligible) {
                        val match = qrName.isEmpty() || peer.name == qrName
                        RadioChoice(peer.name, peer.address, selected == peer.address, match) { selected = peer.address }
                    }
                    if (qrName.isNotEmpty()) Detail("Scanned $qrName", if (selected.isEmpty()) Warn else Mint)
                    if (context.packageManager.hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
                        Detail("Camera access is optional. Scan the installer QR on this phone or enter the code below.")
                        Secondary("Scan pairing QR") {
                            camera.launch(Manifest.permission.CAMERA)
                        }
                    }
                    OutlinedTextField(code, {
                        code = it.take(50)
                        qrName = ""
                    }, label = { Text("32-character pairing code") },
                        modifier = Modifier.fillMaxWidth(), singleLine = true,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
                        visualTransformation = PasswordVisualTransformation())
                    Primary("Connect securely", code.isNotBlank() && selected.isNotBlank() && eligible.any { it.address == selected }) {
                        runCatching { code.codeBytes() }.onSuccess { garage.connect(selected, it) }
                            .onFailure { garage.notice.value = it.message ?: "Check pairing code" }
                    }
                }
                if (address != null) TextButton(onClick = { forget = true }, enabled = progress.isEmpty()) { Text("Forget saved Pi") }
            }
        }
        item {
            Block {
                Label("USB adapter")
                if (!pi.connected) Detail("Connect a Pi to choose its adapter.")
                else {
                    val options = listOf(Adapter("", "Automatic")) + pi.adapters
                    for (item in options) {
                        RadioChoice(item.label, item.key.ifEmpty { "One compatible FTDI adapter" }, pi.selected == item.key,
                            !desktop && progress.isEmpty()) { if (pi.selected != item.key) adapter = item }
                    }
                    if (pi.adapters.isEmpty()) Detail("No compatible USB adapter detected.", Warn)
                    else if (pi.selected.isNotBlank() && pi.adapters.none { it.key == pi.selected }) Detail("Saved adapter is missing.", Warn)
                    if (desktop) Detail("Close the desktop application before changing adapters.", Warn)
                }
            }
        }
        item {
            Block {
                Label("Storage")
                if (pi.total > 0 && pi.connected) {
                    Text("${sizeLabel(pi.free)} available", color = if (pi.warning) Warn else Bright,
                        fontSize = 20.sp, fontWeight = FontWeight.Bold)
                    LinearProgressIndicator(progress = { 1f - pi.free.toFloat() / pi.total }, modifier = Modifier.fillMaxWidth(),
                        color = if (pi.warning) Warn else Mint, trackColor = Line)
                    Detail("${sizeLabel(pi.total)} data partition · Recording pauses at 64 MiB free. Drives are never deleted automatically.")
                } else Detail("Storage details are available when connected.")
            }
        }
        if (pi.connected && pi.sshFingerprint.isNotEmpty()) item {
            Block {
                Label("Wired SSH")
                pi.release?.let {
                    Detail("Pi software · ${it.label}", Bright)
                    if (it.trial) Detail("Trial update. Run the updater with --confirm over Ethernet to keep it. Restarting now restores the previous version.", Warn)
                }
                if (pi.wiredAddress.isBlank()) {
                    Detail("Connect Ethernet to see the Pi’s address. Bluetooth works without it.")
                } else {
                    SelectionContainer { Detail("ssh ms43pi@${pi.wiredAddress}", Bright) }
                    Detail("Check this host fingerprint before signing in.")
                    SelectionContainer { Detail(pi.sshFingerprint) }
                    Detail("Run passwd to change the initial password. The new password survives restarts.")
                }
            }
        }
        item {
            Block {
                Label("Diagnostics")
                Detail("MS43 Pi · Development build · MS43X001")
                Detail(pi.message)
                if (pi.connected) {
                    val power = pi.power
                    Detail(when {
                        power.low == true -> "Pi supply · Low voltage detected. Check the power cable and supply."
                        power.low == null -> "Pi supply · Voltage sensor unavailable"
                        power.secondsAgo != null -> "Pi supply · Last low voltage ${timeLabel(power.secondsAgo)} ago"
                        else -> "Pi supply · No low voltage observed since monitoring started"
                    }, if (power.warn) Red else Muted)
                    power.limitMHz?.let { Detail("CPU limit · $it MHz") }
                    Detail("USB owner · ${pi.owner}\nUptime · ${timeLabel(pi.uptime)}\nClock · ${if (pi.synced) "Synced from phone" else "Unsynchronised"}\nSamples · ${pi.sequence.coerceAtLeast(0)}")
                    pi.activeFile?.let { Detail("Current log · $it") }
                    if (!pi.synced && !desktop) Secondary("Sync phone time") {
                        garage.action("clock", json("epoch" to System.currentTimeMillis() / 1000L))
                    }
                }
                if (desktop) Detail("Close the desktop app to enable shutdown.")
                Secondary("Shut down Pi", pi.connected && !desktop && progress.isEmpty()) { shutdown = true }
            }
        }
    }
    if (shutdown) Confirm("Shut down the Pi?", "The Pi will finish the log and power down. You’ll need to cycle its power to reconnect.",
        "Shut down", { shutdown = false }) {
        shutdown = false
        garage.action("shutdown", json("confirm" to true))
    }
    if (forget) Confirm("Forget this Pi?", "This removes the saved pairing code from this phone. The Android Bluetooth bond stays in system settings.",
        "Forget", { forget = false }) { forget = false; garage.forget() }
    adapter?.let { choice -> Confirm("Switch USB adapter?", "The current log will close before switching to ${choice.label}.",
        "Switch", { adapter = null }) { adapter = null; garage.action("adapter", json("key" to choice.key)) } }
}

@Composable
private fun RadioChoice(label: String, hint: String, chosen: Boolean, enabled: Boolean, pick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(enabled = enabled, onClick = pick).heightIn(min = 48.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        RadioButton(chosen, null, enabled = enabled)
        Column {
            Text(label, color = if (enabled) Bright else Muted)
            Detail(hint)
        }
    }
}
