package dev.agentring.app.ui

import android.content.ContentResolver
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.provider.OpenableColumns
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.IntentCompat
import dev.agentring.app.Graph
import dev.agentring.app.R
import dev.agentring.core.SharedContent
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

/** Receives what the user shares from WhatsApp or any app. Nothing leaves the phone until they press send. */
class ShareActivity : ComponentActivity() {
    companion object {
        /** The same screen for files picked inside the app. */
        fun intent(ctx: android.content.Context, uris: List<Uri>): Intent = Intent(ctx, ShareActivity::class.java)
            .setAction(Intent.ACTION_SEND_MULTIPLE)
            .putParcelableArrayListExtra(Intent.EXTRA_STREAM, ArrayList(uris))
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }

    private class TooLarge : Exception()

    private val uploaded = HashMap<Uri, SharedContent.FileRef>()
    private var textFile: SharedContent.FileRef? = null
    private val clientMsgId = UUID.randomUUID().toString()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val streams = when (intent.action) {
            Intent.ACTION_SEND -> listOfNotNull(IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java))
            Intent.ACTION_SEND_MULTIPLE ->
                IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty().filterNotNull()
            else -> emptyList()
        }
        // Another app may only hand us its own content, never a path or this app's private files.
        val uris = streams.filter { it.scheme == ContentResolver.SCHEME_CONTENT && it.authority?.startsWith(packageName) == false }.distinct()
        val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()?.trim().orEmpty()
        setContent { AgentringTheme { Screen(uris, text) } }
    }

    private fun nameOf(uri: Uri): String = runCatching {
        contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
            ?.use { if (it.moveToFirst()) it.getString(0) else null }
    }.getOrNull()?.takeIf { it.isNotBlank() } ?: "file"

    private fun read(uri: Uri): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        (contentResolver.openInputStream(uri) ?: error("cannot open")).use { input ->
            val buf = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                if (out.size() + n > SharedContent.MAX_FILE_BYTES) throw TooLarge()
                out.write(buf, 0, n)
            }
        }
        return out.toByteArray()
    }

    /** Blocking. A retry sends only what did not get through. */
    private fun send(uris: List<Uri>, words: String, text: String) {
        val api = Graph.api() ?: error("not paired")
        val generation = Graph.messages.generation
        val files = uris.map { u -> uploaded.getOrPut(u) { api.uploadFile(nameOf(u), read(u)) } }.toMutableList()
        var inline = text
        if (text.length > SharedContent.MAX_INLINE_TEXT) {
            files += textFile ?: api.uploadFile("shared-text.txt", text.toByteArray()).also { textFile = it }
            inline = ""
        }
        Graph.messages.upsert(api.postMessage(SharedContent.compose(files, words, inline), clientMsgId = clientMsgId), generation = generation)
    }

    @Composable
    private fun Screen(uris: List<Uri>, text: String) {
        val scope = rememberCoroutineScope()
        val names = remember { uris.map(::nameOf) }
        var words by rememberSaveable { mutableStateOf("") }
        var sending by remember { mutableStateOf(false) }
        var error by remember { mutableStateOf<Int?>(null) }
        val problem = when {
            Graph.pairing.current == null -> R.string.share_not_paired
            uris.isEmpty() && text.isEmpty() -> R.string.share_nothing
            uris.size + (if (text.length > SharedContent.MAX_INLINE_TEXT) 1 else 0) > SharedContent.MAX_FILES -> R.string.share_too_many
            else -> null
        }
        Surface(Modifier.fillMaxSize()) {
            Column(
                Modifier.safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).padding(20.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Text(stringResource(R.string.share_title), style = MaterialTheme.typography.headlineSmall)
                names.forEach { Text("📎 $it", modifier = Modifier.testTag("shared_file")) }
                if (text.isNotEmpty()) {
                    Surface(color = MaterialTheme.colorScheme.surfaceContainer, shape = MaterialTheme.shapes.large) {
                        Text(text, Modifier.fillMaxWidth().padding(14.dp), maxLines = 8, overflow = TextOverflow.Ellipsis)
                    }
                }
                if (problem == null) {
                    OutlinedTextField(
                        value = words,
                        onValueChange = { words = it.take(SharedContent.MAX_WORDS) },
                        label = { Text(stringResource(R.string.share_words)) },
                        enabled = !sending,
                        maxLines = 5,
                        modifier = Modifier.fillMaxWidth().testTag("share_words"),
                    )
                }
                (problem ?: error)?.let { Text(stringResource(it), color = MaterialTheme.colorScheme.error) }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(enabled = problem == null && !sending, modifier = Modifier.testTag("share_send"), onClick = {
                        sending = true
                        error = null
                        scope.launch {
                            try {
                                withContext(Dispatchers.IO) { send(uris, words, text) }
                                startActivity(
                                    Intent(this@ShareActivity, MainActivity::class.java)
                                        .putExtra(MainActivity.EXTRA_OPEN, MainActivity.OPEN_MESSAGES)
                                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                                )
                                finish()
                            } catch (e: CancellationException) {
                                throw e
                            } catch (e: TooLarge) {
                                error = R.string.share_too_large
                            } catch (e: Exception) {
                                error = R.string.share_failed
                            } finally {
                                sending = false
                            }
                        }
                    }) {
                        if (sending) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text(stringResource(R.string.send))
                    }
                    TextButton(onClick = { finish() }) { Text(stringResource(R.string.cancel)) }
                }
            }
        }
    }
}
