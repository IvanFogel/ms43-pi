package net.ms43pi.app

import androidx.compose.ui.unit.IntSize
import kotlin.math.roundToInt

internal enum class ViewerSize {
    FIT, FOCUS, ZOOM;

    companion object {
        fun initial(mode: String) = if (mode == "flashing") FOCUS else FIT
    }
}

internal fun viewerSize(width: Int, height: Int, size: ViewerSize): IntSize {
    if (size != ViewerSize.FOCUS) return IntSize(width, height)
    // The Pi centres a 560 × 560 Flasher window on its 1152 × 720 desktop.
    // Leave room for the title bar and borders even when the keyboard opens.
    val scale = minOf(width / 768f, height / 608f)
    return IntSize(maxOf(width, (1152 * scale).roundToInt()), maxOf(height, (720 * scale).roundToInt()))
}
