package dev.agentring.app

import android.graphics.Bitmap
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import dev.agentring.app.call.CallInfo
import dev.agentring.app.call.CallNotifications
import dev.agentring.app.data.Pairing
import dev.agentring.app.ui.AgentringTheme
import dev.agentring.app.ui.MainScaffold
import dev.agentring.core.Approval
import dev.agentring.core.Message
import dev.agentring.core.shownName
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/** The interface is in English; only what the user and the assistant wrote is in Arabic. */
@RunWith(AndroidJUnit4::class)
class InterfaceTest {
    @get:Rule
    val rule = createComposeRule()

    private val chat = listOf("التيم اشتغل النهارده؟", "أيوه، 45 اشتغلوا.\nالستوك كنترول: 2 من 16.", "${Approval.CARD}\nيبدأ شغل على اللاب توب\n\nقراية بس")

    private fun check(name: String) {
        rule.waitForIdle()
        val arabic = rule.onAllNodes(SemanticsMatcher("any") { true }, useUnmergedTree = true).fetchSemanticsNodes().flatMap { n ->
            n.config.getOrNull(SemanticsProperties.Text).orEmpty().map { it.text } + n.config.getOrNull(SemanticsProperties.ContentDescription).orEmpty()
        }.filter { t -> Graph.messages.messages.value.none { t in it.text } && t.any { it in '\u0600'..'\u06ff' } }
        assertEquals(name, emptyList<String>(), arabic)
        val dir = InstrumentationRegistry.getInstrumentation().targetContext.filesDir
        File(dir, name).outputStream().use { rule.onRoot().captureToImage().asAndroidBitmap().compress(Bitmap.CompressFormat.PNG, 90, it) }
    }

    @Test
    fun onlyTheChatIsArabic() {
        val now = System.currentTimeMillis()
        chat.forEachIndexed { i, t ->
            Graph.messages.upsert(Message("m$i", if (i == 0) Message.FROM_USER else Message.FROM_AGENT, t, createdAt = now - (3 - i) * 100_000L))
        }
        val pairing = Pairing("https://relay.invalid", "r", "dev_1", "x", "x", shownName("الزنجباري"))
        rule.setContent { AgentringTheme { MainScaffold(pairing, mutableStateOf(false)) } }
        check("home.png")
        rule.onNodeWithText("Messages").performClick()
        check("messages.png")
        rule.onNodeWithText("Settings").performClick()
        check("settings.png")
    }

    @Test
    fun theNotificationOffersBothWaysToAnswer() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val now = System.currentTimeMillis()
        val n = CallNotifications.incoming(context, CallInfo("call_1", shownName("الزنجباري"), "تجربة", urgent = false, expiresAt = now + 40_000))
        assertEquals(listOf("Phone"), n.actions.map { it.title.toString() }.filter { it == "Phone" || it == "Headphone" })
        CallNotifications.createChannels(context)
        context.getSystemService(android.app.NotificationManager::class.java).notify(77, n)
    }
}
