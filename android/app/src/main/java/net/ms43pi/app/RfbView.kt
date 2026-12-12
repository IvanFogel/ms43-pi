package net.ms43pi.app

import android.annotation.SuppressLint
import android.content.Context
import android.util.Base64
import android.webkit.JavascriptInterface
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import kotlinx.coroutines.*
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.security.SecureRandom

internal interface DesktopLink {
    var onVideo: ((Int, ByteArray) -> Unit)?
    suspend fun request(op: String, data: JSONObject = JSONObject()): JSONObject
    fun video(kind: Int, generation: Int, data: ByteArray = byteArrayOf())
}

private const val HOST = "appassets.androidplatform.net"

private class LocalAssets(private val context: Context) : WebViewClient() {
    override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest) = true

    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse {
        val uri = request.url
        val path = uri.path?.removePrefix("/").orEmpty()
        val allowed = path == "viewer.html" || path == "viewer.js" ||
            (path.startsWith("novnc/") && path.endsWith(".js") && !path.contains(".."))
        if (allowed && uri.scheme == "https" && uri.host == HOST && uri.port == -1 && request.method == "GET") {
            val stream = runCatching { context.assets.open(path) }.getOrNull()
            if (stream != null) {
                val type = if (path.endsWith(".js")) "text/javascript" else "text/html"
                return WebResourceResponse(type, "utf-8", stream)
            }
        }
        return WebResourceResponse("text/plain", "utf-8", 403, "Denied", emptyMap(), ByteArrayInputStream(byteArrayOf()))
    }
}

/** Only an authenticated RFB stream crosses the local JavaScript bridge. */
@SuppressLint("SetJavaScriptEnabled", "ViewConstructor")
internal class RfbView(context: Context, private val remote: DesktopLink, private val mode: String,
                       private val status: (String) -> Unit) : WebView(context) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val tag = SecureRandom().nextInt(Int.MAX_VALUE - 1) + 1
    @Volatile private var closed = false
    private var attached = false
    private var connected = false

    private val receiver: (Int, ByteArray) -> Unit = { generation, bytes ->
        if (generation == tag && !closed) post {
            if (!closed) {
                if (bytes.isEmpty()) fail()
                else {
                    val encoded = Base64.encodeToString(bytes, Base64.NO_WRAP)
                    evaluateJavascript("window.feed('$encoded')") { ok ->
                        if (!closed) {
                            if (ok == "true") remote.video(CREDIT, tag) else fail()
                        }
                    }
                }
            }
        }
    }

    private fun fail() {
        if (!closed) {
            status("closed")
            detach()
        }
    }

    private fun acceptState(event: String) {
        if (closed) return
        when (event) {
            "ready" -> if (!attached) {
                attached = true
                remote.onVideo = receiver
                scope.launch {
                    try {
                        remote.request("attach", json("mode" to mode, "generation" to tag))
                    } catch (_: Exception) { fail() }
                }
            }
            "connected" -> { connected = true; status(event) }
            "closed" -> fail()
        }
    }

    private inner class Pipe {
        @JavascriptInterface fun write(encoded: String) {
            if (closed || encoded.length > 16384) return
            val bytes = runCatching { Base64.decode(encoded, Base64.NO_WRAP) }.getOrNull() ?: return
            if (bytes.isNotEmpty()) remote.video(VIDEO, tag, bytes)
        }
        @JavascriptInterface fun state(event: String) { post { acceptState(event) } }
    }

    init {
        settings.apply {
            javaScriptEnabled = true
            allowFileAccess = false
            allowContentAccess = false
            blockNetworkLoads = true
            domStorageEnabled = false
            setSupportMultipleWindows(false)
        }
        webViewClient = LocalAssets(context.applicationContext)
        setBackgroundColor(0xff0c1015.toInt())
        addJavascriptInterface(Pipe(), "Pi")
        loadUrl("https://$HOST/viewer.html")
        scope.launch { delay(30000); if (!connected) fail() }
    }

    fun viewport(zoom: Boolean, pan: Boolean) {
        if (connected && !closed) evaluateJavascript("window.viewport($zoom,$pan)", null)
    }

    fun press(symbol: Int, control: Boolean = false) {
        if (connected && !closed) evaluateJavascript("window.key($symbol,$control)", null)
    }

    fun type(text: String) {
        if (connected && !closed) evaluateJavascript("window.typeText(${JSONObject.quote(text)})", null)
    }

    fun detach() {
        if (closed) return
        closed = true
        if (remote.onVideo === receiver) remote.onVideo = null
        scope.cancel()
        if (attached) CoroutineScope(Dispatchers.IO).launch {
            runCatching { withTimeout(3000) { remote.request("detach", json("generation" to tag)) } }
        }
    }

    fun release() {
        detach()
        removeJavascriptInterface("Pi")
        stopLoading()
        destroy()
    }
}
