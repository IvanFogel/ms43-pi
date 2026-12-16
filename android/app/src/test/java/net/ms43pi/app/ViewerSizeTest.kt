package net.ms43pi.app

import androidx.compose.ui.unit.IntSize
import org.junit.Assert.*
import org.junit.Test

class ViewerSizeTest {
    private fun scale(size: IntSize) = minOf(size.width / 1152f, size.height / 720f)

    @Test fun portraitFocusMakesFlasherLargerWithoutLosingItsFrame() {
        for (width in listOf(320, 411, 720, 1080, 1440)) {
            val size = viewerSize(width, width * 2, ViewerSize.FOCUS)
            val fraction = 560f * scale(size) / width
            assertTrue("Flasher occupies $fraction of $width", fraction in 0.70f..0.77f)
        }
    }

    @Test fun focusKeepsTheTitleBarAndBottomControlsVisibleAfterRotationAndKeyboardResize() {
        for ((w, h) in listOf(2400 to 840, 1080 to 430, 411 to 121, 620 to 600, 830 to 1120)) {
            val focused = scale(viewerSize(w, h, ViewerSize.FOCUS))
            assertTrue(focused > scale(IntSize(w, h)))
            // 560 square client plus window manager borders and title bar.
            assertTrue(564 * focused < w)
            assertTrue(588 * focused < h)
        }
    }

    @Test fun fullDesktopAndManualPanUseTheEntireOriginalViewport() {
        for (size in listOf(ViewerSize.FIT, ViewerSize.ZOOM)) {
            assertEquals(IntSize(1080, 1460), viewerSize(1080, 1460, size))
            assertEquals(IntSize(2400, 800), viewerSize(2400, 800, size))
        }
    }

    @Test fun onlyFlasherStartsFocused() {
        assertEquals(ViewerSize.FOCUS, ViewerSize.initial("flashing"))
        assertEquals(ViewerSize.FIT, ViewerSize.initial("tuning"))
    }
}
