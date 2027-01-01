package dev.agentring.app.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.agentring.app.Graph
import dev.agentring.app.R
import dev.agentring.app.data.Pairing
import dev.agentring.app.notify.Notifications
import dev.agentring.core.Approval
import dev.agentring.core.Message
import dev.agentring.core.RelayException
import dev.agentring.core.SharedContent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

@Composable
fun MessagesScreen(pairing: Pairing) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val messages by Graph.messages.messages.collectAsStateWithLifecycle()
    var input by rememberSaveable { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var sendError by remember { mutableStateOf<String?>(null) }
    var overQuota by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()

    DisposableEffect(Unit) {
        AppVisibility.messagesVisible = true
        onDispose { AppVisibility.messagesVisible = false }
    }
    // Opening the thread (or a new message arriving while it's open) marks the agent's messages read.
    LaunchedEffect(messages.size) {
        Notifications.cancelMessages(ctx)
        if (messages.any { it.fromAgent && it.readAt == null }) {
            withContext(Dispatchers.IO) { Graph.api()?.let { runCatching { Graph.messages.markAgentMessagesRead(it) } } }
        }
        if (messages.isNotEmpty()) listState.animateScrollToItem(0)
    }

    Column(Modifier.fillMaxSize().imePadding()) {
        Row(
            Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            val online by Graph.connection.agentOnline.collectAsStateWithLifecycle()
            AgentAvatar(pairing.agentName, size = 40.dp, online = online)
            Text(pairing.agentName, style = MaterialTheme.typography.titleLarge)
        }
        androidx.compose.material3.HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        if (messages.isEmpty()) {
            Column(
                Modifier.weight(1f).fillMaxWidth().padding(32.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
            ) {
                HeroBadge(androidx.compose.ui.res.painterResource(R.drawable.ic_chat), size = 72.dp)
                Text(
                    stringResource(R.string.messages_empty_title),
                    style = MaterialTheme.typography.titleLarge,
                    textAlign = TextAlign.Center,
                )
                Text(
                    stringResource(R.string.messages_empty, pairing.agentName),
                    textAlign = TextAlign.Center,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.testTag("messages_empty"),
                )
            }
        } else {
            val lastReadByAgent = messages.lastOrNull { !it.fromAgent && it.readAt != null }?.msgId
            LazyColumn(
                state = listState,
                reverseLayout = true,
                modifier = Modifier.weight(1f).fillMaxWidth().testTag("message_list"),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                contentPadding = androidx.compose.foundation.layout.PaddingValues(12.dp),
            ) {
                items(messages.asReversed(), key = { it.msgId }) { m ->
                    // One child per item: a reversed list would put the buttons above their message.
                    Column {
                        Bubble(m, showRead = m.msgId == lastReadByAgent)
                        if (Approval.isCard(m)) ApprovalActions(m, messages)
                    }
                }
            }
        }

        sendError?.let {
            Text(
                if (overQuota) stringResource(R.string.message_quota) else stringResource(R.string.send_failed, it),
                color = MaterialTheme.colorScheme.error,
                style = MaterialTheme.typography.bodySmall,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            if (overQuota) PlanDashboardButton(pairing)
        }
        Row(
            Modifier.fillMaxWidth().padding(12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            val pick = androidx.activity.compose.rememberLauncherForActivityResult(
                androidx.activity.result.contract.ActivityResultContracts.OpenMultipleDocuments(),
            ) { uris -> if (uris.isNotEmpty()) ctx.startActivity(ShareActivity.intent(ctx, uris)) }
            androidx.compose.material3.IconButton(onClick = { pick.launch(arrayOf("*/*")) }, modifier = Modifier.testTag("attach")) {
                Icon(androidx.compose.ui.res.painterResource(R.drawable.ic_attach), stringResource(R.string.attach))
            }
            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                placeholder = { Text(stringResource(R.string.message_hint, pairing.agentName)) },
                maxLines = 5,
                shape = RoundedCornerShape(24.dp),
                modifier = Modifier.weight(1f).testTag("message_input"),
            )
            FilledIconButton(
                onClick = {
                    val text = input.trim()
                    if (text.isEmpty() || sending) return@FilledIconButton
                    scope.launch {
                        sending = true
                        sendError = null
                        overQuota = false
                        try {
                            val generation = Graph.messages.generation
                            val api = Graph.api() ?: error("not paired")
                            val m = withContext(Dispatchers.IO) {
                                api.postMessage(text, clientMsgId = UUID.randomUUID().toString())
                            }
                            Graph.messages.upsert(m, generation = generation)
                            input = ""
                        } catch (e: Exception) {
                            sendError = e.message ?: e.javaClass.simpleName
                            overQuota = e is RelayException && e.code == "quota_exceeded"
                        } finally {
                            sending = false
                        }
                    }
                },
                enabled = input.isNotBlank() && !sending,
                modifier = Modifier.size(52.dp).testTag("send_button"),
            ) {
                if (sending) {
                    CircularProgressIndicator(Modifier.padding(10.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.AutoMirrored.Filled.Send, stringResource(R.string.send))
                }
            }
        }
    }
}

/** Approve and refuse buttons under a card. The answer carries the card's id: the runner accepts no other. */
@Composable
private fun ApprovalActions(card: Message, messages: List<Message>) {
    val scope = rememberCoroutineScope()
    var sending by remember(card.msgId) { mutableStateOf(false) }
    var failed by remember(card.msgId) { mutableStateOf(false) }
    var now by remember(card.msgId) { mutableStateOf(System.currentTimeMillis()) }
    LaunchedEffect(card.msgId) {
        while (!Approval.expired(card, now)) {
            kotlinx.coroutines.delay(5_000)
            now = System.currentTimeMillis()
        }
    }
    val answer = Approval.answer(card, messages)
    if (answer != null || Approval.expired(card, now)) {
        Text(
            stringResource(if (answer == null) R.string.approval_expired else R.string.approval_answered, stringResource(if (answer == Approval.YES) R.string.approval_yes else R.string.approval_no)),
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.padding(horizontal = 6.dp, vertical = 4.dp),
        )
        return
    }
    fun send(text: String) {
        if (sending) return
        sending = true
        failed = false
        scope.launch {
            try {
                val generation = Graph.messages.generation
                val api = Graph.api() ?: error("not paired")
                val m = withContext(Dispatchers.IO) {
                    api.postMessage(text, replyTo = card.msgId, clientMsgId = UUID.randomUUID().toString())
                }
                Graph.messages.upsert(m, generation = generation)
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                failed = true
            } finally {
                sending = false
            }
        }
    }
    Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        androidx.compose.material3.Button(
            onClick = { send(Approval.YES) }, enabled = !sending, modifier = Modifier.testTag("approve"),
        ) { Text(stringResource(R.string.approval_yes)) }
        androidx.compose.material3.OutlinedButton(
            onClick = { send(Approval.NO) }, enabled = !sending, modifier = Modifier.testTag("refuse"),
        ) { Text(stringResource(R.string.approval_no)) }
    }
    if (failed) {
        Text(
            stringResource(R.string.approval_failed),
            color = MaterialTheme.colorScheme.error,
            style = MaterialTheme.typography.bodySmall,
        )
    }
}

/** English time label, like the rest of the interface, whatever the phone's language. */
private fun messageTime(at: Long, now: Long = System.currentTimeMillis()): String {
    val zone = java.time.ZoneId.systemDefault()
    val t = java.time.Instant.ofEpochMilli(at).atZone(zone)
    val clock = "%d:%02d %s".format(java.util.Locale.US, (t.hour + 11) % 12 + 1, t.minute, if (t.hour < 12) "AM" else "PM")
    val today = java.time.Instant.ofEpochMilli(now).atZone(zone).toLocalDate()
    return when {
        now - at < 60_000 -> "Now"
        t.toLocalDate() == today -> clock
        t.toLocalDate() == today.minusDays(1) -> "Yesterday $clock"
        else -> "${t.dayOfMonth}/${t.monthValue} $clock"
    }
}

private val LINK = Regex("https?://[^\\s<>\"«»]+")

private val SIGN_IN = Regex("https?://[^\\s<>\"]+/login\\?t=[\\w.-]+")

/** The dashboard's one-time link, shown as a button instead of a page of letters. */
internal fun dashboardLink(text: String): String? = SIGN_IN.find(text)?.value

internal fun withoutDashboardLink(text: String): String = text.replace(SIGN_IN, "").trim()

/** One direction for the whole message, so a line that begins with an English name in an Arabic message stays on the right. */
internal fun directionOf(text: String): androidx.compose.ui.text.style.TextDirection {
    val words = text.replace(LINK, "")
    val arabic = words.count { it in '\u0600'..'\u06FF' }
    val direction = androidx.compose.ui.text.style.TextDirection
    return if (arabic > 0 && arabic * 3 >= words.count { it.isLetter() }) direction.Rtl else direction.Content
}

/** Web links in a message open with a tap. */
private fun linked(text: String) = androidx.compose.ui.text.buildAnnotatedString {
    append(text)
    val style = androidx.compose.ui.text.TextLinkStyles(
        androidx.compose.ui.text.SpanStyle(textDecoration = androidx.compose.ui.text.style.TextDecoration.Underline),
    )
    LINK.findAll(text).forEach { m ->
        val url = m.value.trimEnd('.', ',', '،', ')', '؟', '!', ':')
        addLink(androidx.compose.ui.text.LinkAnnotation.Url(url, style), m.range.first, m.range.first + url.length)
    }
}

@Composable
private fun Bubble(m: Message, showRead: Boolean) {
    val mine = !m.fromAgent
    val ctx = LocalContext.current
    val shared = remember(m.text) { SharedContent.parse(m.text) }
    Column(
        Modifier.fillMaxWidth(),
        horizontalAlignment = if (mine) Alignment.End else Alignment.Start,
    ) {
        shared.files.forEach { SharedFileRow(it) }
        if (shared.text.isNotEmpty()) Surface(
            shape = RoundedCornerShape(
                topStart = 18.dp, topEnd = 18.dp,
                bottomStart = if (mine) 18.dp else 4.dp, bottomEnd = if (mine) 4.dp else 18.dp,
            ),
            color = if (mine) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainer,
            contentColor = if (mine) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
            border = if (mine) null else androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
            modifier = Modifier.widthIn(max = 300.dp),
        ) {
            val dashboard = if (mine) null else dashboardLink(shared.text)
            Column(Modifier.padding(horizontal = 14.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(linked(if (dashboard == null) shared.text else withoutDashboardLink(shared.text)), style = MaterialTheme.typography.bodyLarge.copy(textDirection = directionOf(shared.text)))
                if (dashboard != null) {
                    val uris = androidx.compose.ui.platform.LocalUriHandler.current
                    androidx.compose.material3.Button(
                        onClick = { runCatching { uris.openUri(dashboard) } }, modifier = Modifier.testTag("open_dashboard"),
                    ) { Text(stringResource(R.string.open_the_dashboard)) }
                }
            }
        }
        val time = messageTime(m.createdAt)
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                if (showRead) "$time · ${stringResource(R.string.read)}" else time,
                style = MaterialTheme.typography.labelSmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp),
            )
            if (!mine && shared.text.isNotEmpty() && !Approval.isCard(m) && dashboardLink(shared.text) == null) {
                androidx.compose.material3.TextButton(
                    onClick = { shareText(ctx, shared.text) }, modifier = Modifier.testTag("share_text"),
                ) { Text(stringResource(R.string.share), style = MaterialTheme.typography.labelMedium) }
            }
        }
    }
}
