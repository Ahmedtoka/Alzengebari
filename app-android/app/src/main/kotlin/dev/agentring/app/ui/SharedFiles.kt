package dev.agentring.app.ui

import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.webkit.MimeTypeMap
import android.widget.Toast
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import dev.agentring.app.Graph
import dev.agentring.app.R
import dev.agentring.core.SharedContent
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

/** Downloads into the app's cache (once) and hands out a read-only address for it. */
private fun fetch(ctx: Context, f: SharedContent.FileRef): Uri {
    val file = File(File(ctx.cacheDir, "files/${f.id}"), SharedContent.safeName(f.name))
    if (!file.exists()) (Graph.api() ?: error("not paired")).downloadFile(f.id, file)
    return FileProvider.getUriForFile(ctx, "${ctx.packageName}.files", file)
}

private fun mimeOf(name: String): String =
    MimeTypeMap.getSingleton().getMimeTypeFromExtension(name.substringAfterLast('.', "").lowercase()) ?: "application/octet-stream"

/** The phone's own share sheet: the user picks WhatsApp and the person, and presses send there. */
fun shareText(ctx: Context, text: String) {
    val i = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
    ctx.startActivity(Intent.createChooser(i, null))
}

@Composable
fun SharedFileRow(f: SharedContent.FileRef) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    var busy by remember(f.id) { mutableStateOf(false) }
    fun withFile(use: (Uri) -> Unit) {
        if (busy) return
        busy = true
        scope.launch {
            try {
                use(withContext(Dispatchers.IO) { fetch(ctx, f) })
            } catch (e: CancellationException) {
                throw e
            } catch (e: ActivityNotFoundException) {
                Toast.makeText(ctx, R.string.file_no_app, Toast.LENGTH_LONG).show()
            } catch (e: Exception) {
                Toast.makeText(ctx, R.string.file_failed, Toast.LENGTH_LONG).show()
            } finally {
                busy = false
            }
        }
    }
    Column {
        Text("📎 ${f.name}", style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 6.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            TextButton(enabled = !busy, modifier = Modifier.testTag("open_file"), onClick = {
                withFile { uri ->
                    ctx.startActivity(
                        Intent(Intent.ACTION_VIEW).setDataAndType(uri, mimeOf(f.name)).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION),
                    )
                }
            }) { Text(stringResource(R.string.file_open)) }
            TextButton(enabled = !busy, modifier = Modifier.testTag("share_file"), onClick = {
                withFile { uri ->
                    val i = Intent(Intent.ACTION_SEND).setType(mimeOf(f.name)).putExtra(Intent.EXTRA_STREAM, uri)
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                    i.clipData = ClipData.newRawUri(null, uri)
                    ctx.startActivity(Intent.createChooser(i, null))
                }
            }) { Text(stringResource(R.string.share)) }
            if (busy) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
        }
    }
}
