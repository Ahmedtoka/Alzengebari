package dev.agentring.app

import android.graphics.Bitmap
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.swipeUp
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.agentring.app.call.CallInfo
import dev.agentring.app.call.CallUi
import dev.agentring.app.ui.AgentringTheme
import dev.agentring.app.ui.CallScreen
import dev.agentring.core.shownName
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** The buttons of a call stay on the screen, however long its text and however large the font. */
@RunWith(AndroidJUnit4::class)
class CallScreenTest {
    @get:Rule
    val rule = createComposeRule()

    private val info = CallInfo("call_1", shownName("الزنجباري"), "كلام طويل جدًا عن نتيجة الشغل اللي طلبته. ".repeat(12), urgent = true, expiresAt = 0)

    private fun shot(name: String) {
        val dir = InstrumentationRegistry.getInstrumentation().targetContext.filesDir
        File(dir, name).outputStream().use {
            rule.onNodeWithTag("phone").captureToImage().asAndroidBitmap().compress(Bitmap.CompressFormat.PNG, 90, it)
        }
    }

    @Test
    fun buttonsStayWithLongTextAndLargeFont() {
        val state = mutableStateOf<CallUi>(CallUi.Incoming(info))
        val font = mutableStateOf(1f)
        val taps = mutableListOf<String>()
        rule.setContent {
            CompositionLocalProvider(LocalDensity provides Density(LocalDensity.current.density, font.value)) {
                AgentringTheme {
                    Box(Modifier.requiredSize(360.dp, 640.dp).testTag("phone")) {
                        CallScreen(state.value, false, { taps += if (it) "speaker" else "ear" }, { taps += "no" }, { taps += "end" }, {}, {})
                    }
                }
            }
        }
        for (scale in listOf(1f, 1.6f)) {
            font.value = scale
            state.value = CallUi.Incoming(info)
            for (tag in listOf("call_decline", "call_answer", "call_answer_speaker")) rule.onNodeWithTag(tag).assertIsDisplayed()
            shot("incoming-$scale.png")
            state.value = CallUi.Active(info, since = 0, speaker = true)
            for (tag in listOf("call_mute", "call_speaker", "call_hang_up")) rule.onNodeWithTag(tag).assertIsDisplayed()
            rule.onNodeWithTag("call_info").performTouchInput { swipeUp() }
            rule.onNodeWithTag("call_hang_up").assertIsDisplayed()
            shot("active-$scale.png")
        }
        rule.onNodeWithTag("call_hang_up").performClick()
        state.value = CallUi.Incoming(info)
        rule.onNodeWithTag("call_answer_speaker").performClick()
        rule.onNodeWithTag("call_answer").performClick()
        rule.runOnIdle { assertEquals(listOf("end", "speaker", "ear"), taps) }
    }
}
