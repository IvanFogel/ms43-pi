package net.ms43pi.app

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Base64
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.security.MessageDigest

internal data class Entry(val area: String, val name: String, val size: Long, val duration: Long) {
    fun ref() = json("area" to area, "name" to name)
}

internal class Files(private val context: Context, private val remote: Connection, val progress: (String) -> Unit) {
    private val resolver = context.contentResolver

    suspend fun list(area: String): List<Entry> {
        val items = mutableListOf<Entry>()
        var offset = 0
        do {
            val page = remote.request("list", json("area" to area, "offset" to offset))
            val array = page.getJSONArray("items")
            for (i in 0 until array.length()) {
                val row = array.getJSONObject(i)
                items += Entry(area, row.getString("name"), row.getLong("size"), row.optLong("duration"))
            }
            offset = page.optInt("next", -1)
        } while (offset >= 0)
        return items
    }

    suspend fun upload(uri: Uri, licence: Boolean): String {
        val name = resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use {
            if (it.moveToFirst()) it.getString(0) else null
        } ?: throw IOException("The file has no name.")
        val ext = name.substringAfterLast('.').lowercase()
        val max = if (licence) {
            require(ext == "lic") { "Select the downloaded .lic file." }
            512 * 1024
        } else {
            require(ext in listOf("bin", "xdf")) { "Choose a BIN or XDF." }
            if (ext == "bin") 512 * 1024 else 32 * 1024 * 1024
        }
        val tmp = File.createTempFile("send-", ".part", context.cacheDir)
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            var n = 0
            val buf = ByteArray(24576)
            resolver.openInputStream(uri)?.use { src ->
                tmp.outputStream().use { out ->
                    while (true) {
                        val count = src.read(buf)
                        if (count < 0) break
                        n += count
                        require(n <= max) { "File exceeds the size limit." }
                        out.write(buf, 0, count)
                        digest.update(buf, 0, count)
                    }
                }
            } ?: throw IOException("Unable to read the selected file.")
            val sha = digest.digest().hex()
            remote.request("upload", json("name" to name, "size" to n, "sha256" to sha))
            var offset = 0
            tmp.inputStream().use { stream ->
                while (offset < n) {
                    val count = stream.read(buf)
                    check(count > 0)
                    val block = Base64.encodeToString(buf, 0, count, Base64.NO_WRAP)
                    val ack = remote.request("put", json("offset" to offset, "data" to block))
                    offset += count
                    check(ack.getInt("offset") == offset)
                    progress("Sending $name   ${offset.toLong() * 100 / n}%")
                }
            }
            check(remote.request("commit").getString("sha256") == sha) { "Upload integrity check failed." }
            return sha
        } catch (e: Exception) {
            runCatching { remote.request("cancel") }
            throw e
        } finally { tmp.delete() }
    }

    suspend fun download(entry: Entry, uri: Uri): String {
        val tmp = File.createTempFile("receive-", ".part", context.cacheDir)
        try {
            val length = remote.request("download", entry.ref()).getLong("size")
            require(length in 0..(context.cacheDir.usableSpace - 8L * 1024 * 1024)) { "Free more phone storage." }
            val digest = MessageDigest.getInstance("SHA-256")
            var offset = 0L
            var expected: String
            tmp.outputStream().use { out ->
                do {
                    val reply = remote.request("get", json("offset" to offset))
                    val bytes = Base64.decode(reply.getString("data"), Base64.NO_WRAP)
                    out.write(bytes)
                    digest.update(bytes)
                    offset += bytes.size
                    check(offset <= length && reply.getLong("offset") == offset && (bytes.isNotEmpty() || length == 0L))
                    progress("Receiving ${entry.name}   ${offset * 100 / length.coerceAtLeast(1)}%")
                    expected = if (reply.isNull("sha256")) "" else reply.getString("sha256")
                } while (expected.isEmpty())
            }
            check(length == offset && digest.digest().hex() == expected) { "Download integrity check failed." }
            resolver.openOutputStream(uri, "wt")?.use { out -> tmp.inputStream().use { it.copyTo(out) } }
                ?: throw IOException("Cannot save the selected document.")
            resolver.openInputStream(uri)?.use { src ->
                val buf = ByteArray(65536)
                while (true) {
                    val n = src.read(buf)
                    if (n < 0) break
                    digest.update(buf, 0, n)
                }
                check(digest.digest().hex() == expected) { "The saved document failed verification." }
            } ?: throw IOException("Cannot verify the saved document.")
            return expected
        } catch (e: Exception) {
            runCatching { remote.request("cancel") }
            throw e
        } finally { tmp.delete() }
    }
}
