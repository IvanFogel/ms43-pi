package net.ms43pi.app

import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri

internal const val BENCH_WARNING =
    "Tested on one bench-connected MS43 only. Any function may behave unexpectedly. Use at your own risk."

private val notices = mapOf(
    "GNU GPL v3" to "notices/GPL-3.0-only.txt",
    "Apache 2.0" to "notices/Apache-2.0.txt",
    "ZXing notice" to "notices/ZXing-NOTICE.txt",
    "noVNC authors" to "novnc/AUTHORS",
    "noVNC licences" to "novnc/LICENSE.txt",
    "Mozilla Public License 2.0" to "novnc/docs/LICENSE.MPL-2.0",
    "BSD 2-Clause" to "novnc/docs/LICENSE.BSD-2-Clause",
    "BSD 3-Clause" to "novnc/docs/LICENSE.BSD-3-Clause",
    "SIL Open Font License 1.1" to "novnc/docs/LICENSE.OFL-1.1",
    "pako MIT licence" to "novnc/vendor/pako/LICENSE"
)

@Composable
internal fun Credits(close: () -> Unit) {
    val context = LocalContext.current
    var selected by rememberSaveable { mutableStateOf<String?>(null) }
    val contents = rememberLazyListState()
    val asset = notices[selected]
    val back = { if (asset == null) close() else selected = null }
    AlertDialog(
        onDismissRequest = back,
        title = { Text(selected ?: "Credits and licences") },
        text = {
            val bounds = Modifier.fillMaxWidth().heightIn(max = 440.dp)
            if (asset == null) {
                LazyColumn(bounds, state = contents, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    item { Label("MS43 Pi · GPL-3.0-only", Mint) }
                    item { Detail("© 2026 IvanFogel and MS43 Pi contributors. Supplied without warranty.") }
                    item { Detail(BENCH_WARNING, Warn) }
                    item { Label("On the Pi") }
                    item { Detail("MS43 Tuner and MS43X001_CUSTOM by raph559. Three-slot switching by HRT Performance, integrated by IvanFogel. MS43X001, logging definition and optional MS4X Flasher by the MS4X Dev Team.") }
                    item { Label("On Android") }
                    item { Detail("Remote desktop by noVNC and pako. Android startup fix adapted from zk-wz’s noVNC pull request #2053. QR scanning by ZXing and JourneyApps. Built with AndroidX, Jetpack Compose and Kotlin.") }
                    item {
                        Secondary("Sources on GitHub ↗") {
                            val url = "https://github.com/IvanFogel/ms43-pi/blob/main/notices/THIRD_PARTY.md"
                            runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, url.toUri())) }
                                .onFailure { Toast.makeText(context, "No web browser available.", Toast.LENGTH_SHORT).show() }
                        }
                    }
                    item { Label("Offline notices") }
                    items(notices.keys.toList()) { name -> Secondary(name) { selected = name } }
                }
            } else {
                val paragraphs = remember(asset) {
                    context.assets.open(asset).bufferedReader().use { it.readText() }.split("\n\n")
                }
                LazyColumn(bounds, verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    items(paragraphs) { paragraph -> SelectionContainer { Detail(paragraph, Bright) } }
                }
            }
        },
        confirmButton = { TextButton(onClick = back) { Text(if (asset == null) "Close" else "Back") } }
    )
}
