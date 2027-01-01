package dev.agentring.app.ui

import android.Manifest
import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.background
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import dev.agentring.app.BuildConfig
import dev.agentring.app.Graph
import dev.agentring.app.R
import dev.agentring.app.call.CallPermissions
import dev.agentring.app.call.CallUi
import dev.agentring.app.call.JoinOffer
import dev.agentring.app.data.Pairing
import dev.agentring.app.notify.Notifications
import dev.agentring.app.push.PushState
import dev.agentring.core.RelaySocket
import dev.agentring.core.SharedContent
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.util.UUID

private enum class Tab { HOME, MESSAGES, SETTINGS }

@Composable
fun MainScaffold(pairing: Pairing, openMessages: MutableState<Boolean>) {
    var tab by rememberSaveable { mutableStateOf(Tab.HOME) }
    LaunchedEffect(openMessages.value) {
        if (openMessages.value) {
            tab = Tab.MESSAGES
            openMessages.value = false
        }
    }
    val messages by Graph.messages.messages.collectAsStateWithLifecycle()
    val unread = messages.count { it.fromAgent && it.readAt == null }

    Scaffold(
        bottomBar = {
            NavigationBar(containerColor = MaterialTheme.colorScheme.surfaceContainer, tonalElevation = 0.dp) {
                NavigationBarItem(
                    selected = tab == Tab.HOME,
                    onClick = { tab = Tab.HOME },
                    icon = { Icon(Icons.Filled.Home, null) },
                    label = { Text(stringResource(R.string.tab_home)) },
                    modifier = Modifier.testTag("tab_home"),
                )
                NavigationBarItem(
                    selected = tab == Tab.MESSAGES,
                    onClick = { tab = Tab.MESSAGES },
                    icon = {
                        BadgedBox(badge = { if (unread > 0 && tab != Tab.MESSAGES) Badge { Text("$unread") } }) {
                            Icon(painterResource(R.drawable.ic_chat), null)
                        }
                    },
                    label = { Text(stringResource(R.string.tab_messages)) },
                    modifier = Modifier.testTag("tab_messages"),
                )
                NavigationBarItem(
                    selected = tab == Tab.SETTINGS,
                    onClick = { tab = Tab.SETTINGS },
                    icon = { Icon(Icons.Filled.Settings, null) },
                    label = { Text(stringResource(R.string.tab_settings)) },
                    modifier = Modifier.testTag("tab_settings"),
                )
            }
        },
    ) { padding ->
        Column(Modifier.padding(padding).fillMaxSize()) {
            val call by Graph.calls.state.collectAsStateWithLifecycle()
            (call as? CallUi.Incoming)?.let { RingingBar(it) }
            Box(Modifier.weight(1f).fillMaxWidth()) {
                when (tab) {
                    Tab.HOME -> HomeScreen(pairing) { tab = Tab.MESSAGES }
                    Tab.MESSAGES -> MessagesScreen(pairing)
                    Tab.SETTINGS -> SettingsScreen(pairing)
                }
            }
        }
    }
}

/** Android can hide the ringing notice while the app is open, so a call can always be answered from inside the app too. */
@Composable
private fun RingingBar(call: CallUi.Incoming) {
    val ctx = LocalContext.current
    fun answer(speaker: Boolean) = ctx.startActivity(CallActivity.answerIntent(ctx, call.info.callId, speaker))
    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, modifier = Modifier.fillMaxWidth().testTag("ringing_bar")) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 14.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
            Column {
                Text(stringResource(R.string.call_incoming), style = MaterialTheme.typography.titleMedium)
                if (call.info.reason.isNotBlank()) {
                    Text(call.info.reason, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = Graph.calls::decline,
                    colors = ButtonDefaults.buttonColors(containerColor = CallRed, contentColor = Color.White),
                    modifier = Modifier.weight(1f).testTag("ringing_decline"),
                ) { Text(stringResource(R.string.call_decline), maxLines = 1) }
                OutlinedButton(onClick = { answer(false) }, modifier = Modifier.weight(1f).testTag("ringing_phone")) {
                    Text(stringResource(R.string.call_answer_ear).replaceFirstChar { it.uppercase() }, maxLines = 1)
                }
                Button(
                    onClick = { answer(true) },
                    colors = ButtonDefaults.buttonColors(containerColor = CallGreen, contentColor = Color.White),
                    modifier = Modifier.weight(1f).testTag("ringing_answer"),
                ) { Text(stringResource(R.string.call_answer), maxLines = 1) }
            }
        }
    }
}

@Composable
private fun HomeScreen(pairing: Pairing, openMessages: () -> Unit) {
    val relay by Graph.connection.relayState.collectAsStateWithLifecycle()
    val agent by Graph.connection.agentOnline.collectAsStateWithLifecycle()
    val revoked by Graph.pairing.revoked.collectAsStateWithLifecycle()
    val joinOffer by Graph.calls.joinOffer.collectAsStateWithLifecycle()
    val status by Graph.connection.status.collectAsStateWithLifecycle()
    val messages by Graph.messages.messages.collectAsStateWithLifecycle()
    val colors = LocalStatusColors.current
    var input by rememberSaveable { mutableStateOf("") }
    var sending by remember { mutableStateOf(false) }
    var failed by remember { mutableStateOf(false) }

    fun ask(text: String) {
        if (text.isBlank() || sending) return
        sending = true
        failed = false
        Graph.appScope.launch(Dispatchers.Main.immediate) {
            try {
                val generation = Graph.messages.generation
                val api = Graph.api() ?: error("not paired")
                val m = withContext(Dispatchers.IO) { api.postMessage(text.trim(), clientMsgId = UUID.randomUUID().toString()) }
                Graph.messages.upsert(m, generation = generation)
                input = ""
                openMessages()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failed = true
            } finally {
                sending = false
            }
        }
    }

    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState())) {
        KangaStrip()
        Column(Modifier.padding(horizontal = 20.dp, vertical = 20.dp), verticalArrangement = Arrangement.spacedBy(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                AgentAvatar(pairing.agentName, online = agent)
                Column(Modifier.weight(1f)) {
                    Text("Alzengebari", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.testTag("agent_name"))
                    val (label, color) = when {
                        relay != RelaySocket.State.CONNECTED -> stringResource(R.string.home_no_server) to colors.bad
                        agent == true -> stringResource(R.string.home_ready) to colors.ok
                        agent == false -> stringResource(R.string.home_away) to colors.bad
                        else -> stringResource(R.string.agent_unknown) to colors.idle
                    }
                    Text(label, style = MaterialTheme.typography.bodyMedium, color = color)
                }
            }

            joinOffer?.let { JoinCallCard(it) }

            if (revoked) {
                Surface(color = MaterialTheme.colorScheme.errorContainer, shape = MaterialTheme.shapes.large) {
                    Column(Modifier.padding(20.dp).fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        Text(stringResource(R.string.revoked_title), style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onErrorContainer)
                        Text(stringResource(R.string.revoked_body), color = MaterialTheme.colorScheme.onErrorContainer)
                        Button(onClick = { Graph.unpair() }) { Text(stringResource(R.string.pair_again)) }
                    }
                }
            }

            OutlinedTextField(
                value = input,
                onValueChange = { input = it },
                placeholder = { Text(stringResource(R.string.home_ask)) },
                minLines = 2,
                maxLines = 6,
                shape = MaterialTheme.shapes.large,
                colors = OutlinedTextFieldDefaults.colors(
                    unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainer,
                    focusedContainerColor = MaterialTheme.colorScheme.surfaceContainer,
                    unfocusedBorderColor = MaterialTheme.colorScheme.outlineVariant,
                ),
                trailingIcon = {
                    FilledIconButton(
                        onClick = { ask(input) },
                        enabled = input.isNotBlank() && !sending && !revoked,
                        modifier = Modifier.padding(end = 8.dp).testTag("home_send"),
                    ) {
                        if (sending) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                        else Icon(Icons.AutoMirrored.Filled.Send, stringResource(R.string.send))
                    }
                },
                modifier = Modifier.fillMaxWidth().testTag("home_input"),
            )
            if (failed) Text(stringResource(R.string.home_failed), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)

            CallAgentButton(pairing, relayConnected = relay == RelaySocket.State.CONNECTED, agentOnline = agent == true, revoked = revoked)
            status?.callTime?.let { CallTimeCard(it) }
            if (!rememberCallsReady()) CallReadinessCard()

            messages.lastOrNull { it.fromAgent }?.let { last ->
                BrandCard(onClick = openMessages, modifier = Modifier.testTag("last_reply")) {
                    Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(stringResource(R.string.home_last), style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        val shared = remember(last.text) { SharedContent.parse(last.text) }
                        Text(
                            withoutDashboardLink(shared.text).ifEmpty { shared.files.joinToString { it.name } },
                            style = MaterialTheme.typography.bodyLarge, maxLines = 4, overflow = TextOverflow.Ellipsis,
                        )
                    }
                }
            }

            Column {
                // The interface is in English; the conversation, and so what these send, is in Arabic.
                AskRow(stringResource(R.string.home_dashboard), !sending && !revoked, "ask_dashboard") { ask("داش بورد") }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                AskRow(stringResource(R.string.ask_overnight), !sending && !revoked, "ask_overnight") { ask("عملت إيه بالليل؟") }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                AskRow(stringResource(R.string.ask_today), !sending && !revoked, "ask_today") { ask("إيه اللي اتعمل النهارده؟") }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                AskRow(stringResource(R.string.ask_dates), !sending && !revoked, "ask_dates") { ask("إيه مواعيدي الجاية؟") }
            }
        }
    }
}

/** One thing to ask for with a tap. */
@Composable
private fun AskRow(text: String, enabled: Boolean, tag: String, onClick: () -> Unit) {
    Surface(onClick = onClick, enabled = enabled, color = Color.Transparent, modifier = Modifier.fillMaxWidth().testTag(tag)) {
        Row(Modifier.padding(vertical = 14.dp, horizontal = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(text, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
            Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

/** What works and what does not: the server, the assistant and notifications. */
@Composable
private fun ConnectionCard() {
    val relay by Graph.connection.relayState.collectAsStateWithLifecycle()
    val agent by Graph.connection.agentOnline.collectAsStateWithLifecycle()
    val push by Graph.push.state.collectAsStateWithLifecycle()
    val colors = LocalStatusColors.current
    BrandCard {
        Column(Modifier.padding(vertical = 8.dp)) {
            val (relayText, relayColor) = when (relay) {
                RelaySocket.State.CONNECTED -> stringResource(R.string.connected) to colors.ok
                RelaySocket.State.CONNECTING -> stringResource(R.string.connecting) to colors.warn
                RelaySocket.State.DISCONNECTED -> stringResource(R.string.offline) to colors.bad
            }
            StatusRow(stringResource(R.string.status_relay), relayText, relayColor, "relay_status")
            val (agentText, agentColor) = when (agent) {
                true -> stringResource(R.string.online) to colors.ok
                false -> stringResource(R.string.offline) to colors.bad
                null -> stringResource(R.string.unknown) to colors.idle
            }
            StatusRow(stringResource(R.string.status_agent), agentText, agentColor, "agent_status")
            val (pushText, pushColor) = when (val s = push) {
                PushState.Registered -> stringResource(R.string.push_registered) to colors.ok
                PushState.Registering -> stringResource(R.string.push_registering) to colors.warn
                PushState.NotConfigured -> stringResource(R.string.push_not_configured) to colors.warn
                is PushState.Unavailable -> stringResource(R.string.push_unavailable, s.reason) to colors.bad
                is PushState.Error -> stringResource(R.string.push_error, s.message) to colors.bad
            }
            StatusRow(stringResource(R.string.status_push), pushText, pushColor, "push_status")
        }
    }
}

/** "Call agent" (M4): places a call to the agent and opens the call screen. */
@Composable
private fun CallAgentButton(pairing: Pairing, relayConnected: Boolean, agentOnline: Boolean, revoked: Boolean) {
    val ctx = LocalContext.current
    val call by Graph.calls.state.collectAsStateWithLifecycle()
    var placing by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<Int?>(null) }
    LaunchedEffect(relayConnected, agentOnline) { error = null }
    val idle = call == null || call is CallUi.Ended

    fun place(meeting: Boolean = false) {
        placing = true
        error = null
        // Not the composition's scope: leaving the screen mid-request must not orphan a ringing call.
        Graph.appScope.launch(Dispatchers.Main.immediate) {
            val failure = Graph.calls.callAgent(if (meeting) "meeting" else null)
            placing = false
            if (failure == null) ctx.startActivity(CallActivity.outgoingIntent(ctx)) else error = failure
        }
    }
    // Go on either way: without the microphone the user can still hear the agent.
    val mic = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { place() }
    // A meeting without the microphone would record nothing.
    val micForMeeting = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { if (it) place(meeting = true) }

    val enabled = relayConnected && agentOnline && idle && !placing && !revoked
    val hint = when {
        error != null -> stringResource(error!!)
        placing -> stringResource(R.string.call_calling, pairing.agentName)
        !relayConnected -> stringResource(R.string.call_agent_needs_relay)
        !agentOnline -> stringResource(R.string.call_agent_offline)
        !idle -> stringResource(R.string.call_agent_in_call)
        else -> stringResource(R.string.call_agent_hint, pairing.agentName)
    }
    Surface(
        onClick = { if (CallPermissions.hasMic(ctx)) place() else mic.launch(Manifest.permission.RECORD_AUDIO) },
        enabled = enabled,
        shape = MaterialTheme.shapes.large,
        color = if (enabled || placing) Sea else MaterialTheme.colorScheme.surfaceContainer,
        contentColor = if (enabled || placing) Color.White else MaterialTheme.colorScheme.onSurfaceVariant,
        border = if (enabled || placing) null else androidx.compose.foundation.BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
        modifier = Modifier.fillMaxWidth().testTag("call_agent"),
    ) {
        Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(16.dp)) {
            Box(
                Modifier.size(56.dp).background(if (enabled || placing) Brass else MaterialTheme.colorScheme.outlineVariant, CircleShape),
                contentAlignment = Alignment.Center,
            ) {
                val ink = Color(0xFF062624)
                if (placing) CircularProgressIndicator(Modifier.size(26.dp), color = ink, strokeWidth = 3.dp)
                else Icon(painterResource(R.drawable.ic_call), null, Modifier.size(28.dp), tint = ink)
            }
            Column(Modifier.weight(1f)) {
                Text(stringResource(R.string.call_agent_named, pairing.agentName), style = MaterialTheme.typography.titleLarge)
                Text(
                    hint,
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (error != null && !enabled) MaterialTheme.colorScheme.error else androidx.compose.material3.LocalContentColor.current,
                    modifier = Modifier.testTag("call_agent_hint"),
                )
            }
        }
    }
    OutlinedButton(
        onClick = { if (CallPermissions.hasMic(ctx)) place(meeting = true) else micForMeeting.launch(Manifest.permission.RECORD_AUDIO) },
        enabled = enabled,
        shape = MaterialTheme.shapes.large,
        modifier = Modifier.fillMaxWidth().testTag("start_meeting"),
    ) {
        Icon(painterResource(R.drawable.ic_mic), null, Modifier.size(20.dp))
        Text(stringResource(R.string.start_meeting), Modifier.padding(start = 10.dp, top = 6.dp, bottom = 6.dp))
    }
    if (error == R.string.call_agent_quota) PlanDashboardButton(pairing)
}

/** Plan limit reached on the hosted service: a way to its web dashboard (usage and plan). */
@Composable
internal fun PlanDashboardButton(pairing: Pairing) {
    val url = pairing.dashboardUrl() ?: return
    val ctx = LocalContext.current
    TextButton(
        onClick = { runCatching { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) } },
        modifier = Modifier.testTag("plan_dashboard"),
    ) { Text(stringResource(R.string.plan_open_dashboard)) }
}

/** A group call is going on without this phone: join it. */
@Composable
private fun JoinCallCard(offer: JoinOffer) {
    val ctx = LocalContext.current
    Surface(
        color = MaterialTheme.colorScheme.primaryContainer,
        shape = MaterialTheme.shapes.large,
        modifier = Modifier.fillMaxWidth().testTag("join_call_card"),
    ) {
        Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.call_in_progress_with, offer.info.agentName), style = MaterialTheme.typography.titleMedium)
            if (offer.info.reason.isNotBlank()) Text(offer.info.reason, style = MaterialTheme.typography.bodyMedium)
            Button(
                onClick = { ctx.startActivity(CallActivity.joinIntent(ctx, offer.info)) },
                modifier = Modifier.fillMaxWidth().testTag("join_call"),
            ) {
                Icon(Icons.Filled.Call, null)
                Spacer(Modifier.width(8.dp))
                Text(stringResource(R.string.call_join))
            }
        }
    }
}

@Composable
private fun StatusRow(label: String, value: String, color: Color, tag: String) {
    Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Text(label, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(8.dp).background(color, CircleShape))
            Spacer(Modifier.width(8.dp))
            Text(value, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.testTag(tag))
        }
    }
}

@Composable
private fun SettingsScreen(pairing: Pairing) {
    val ctx = LocalContext.current
    var confirmUnpair by remember { mutableStateOf(false) }
    val status by Graph.connection.status.collectAsStateWithLifecycle()
    Column(
        Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text(stringResource(R.string.tab_settings), style = MaterialTheme.typography.headlineMedium)

        SectionLabel(stringResource(R.string.connection))
        ConnectionCard()
        SectionLabel(stringResource(R.string.settings_pairing))
        BrandCard {
            Column(Modifier.padding(vertical = 6.dp)) {
                InfoRow(stringResource(R.string.settings_agent), pairing.agentName)
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                InfoRow(stringResource(R.string.settings_relay), pairing.relayUrl)
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                InfoRow(stringResource(R.string.settings_device), pairing.deviceId)
            }
        }

        SectionLabel(stringResource(R.string.settings_calls))
        CallReadinessCard(showHeader = false)
        status?.let { VoiceSetting(it) }
        BrandCard {
            var useTelecom by remember { mutableStateOf(Graph.settings.useTelecom) }
            Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Column(Modifier.weight(1f)) {
                    Text(stringResource(R.string.settings_use_telecom), style = MaterialTheme.typography.bodyLarge)
                    Text(
                        stringResource(R.string.settings_use_telecom_hint),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(
                    checked = useTelecom,
                    onCheckedChange = {
                        useTelecom = it
                        Graph.settings.useTelecom = it
                    },
                    modifier = Modifier.testTag("use_telecom"),
                )
            }
        }

        SectionLabel(stringResource(R.string.settings_more))
        OutlinedButton(
            onClick = { Notifications.showTest(ctx) },
            modifier = Modifier.fillMaxWidth().height(48.dp).testTag("test_notification"),
        ) { Text(stringResource(R.string.test_notification)) }
        if (pairing.isCloud()) {
            OutlinedButton(
                onClick = { ctx.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(BuildConfig.CLOUD_URL + "/app"))) },
                modifier = Modifier.fillMaxWidth().height(48.dp),
            ) { Text(stringResource(R.string.open_dashboard)) }
        }
        OutlinedButton(onClick = { confirmUnpair = true }, modifier = Modifier.fillMaxWidth().height(48.dp).testTag("unpair")) {
            Text(stringResource(R.string.unpair), color = MaterialTheme.colorScheme.error)
        }
        Text(
            stringResource(R.string.settings_footer, BuildConfig.VERSION_NAME),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
            modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp),
        )
    }
    if (confirmUnpair) {
        AlertDialog(
            onDismissRequest = { confirmUnpair = false },
            title = { Text(stringResource(R.string.unpair)) },
            text = { Text(stringResource(R.string.unpair_confirm, pairing.deviceId)) },
            confirmButton = {
                TextButton(onClick = {
                    confirmUnpair = false
                    Graph.unpair()
                }, modifier = Modifier.testTag("unpair_confirm")) { Text(stringResource(R.string.unpair), color = MaterialTheme.colorScheme.error) }
            },
            dismissButton = { TextButton(onClick = { confirmUnpair = false }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

@Composable
private fun SectionLabel(text: String) {
    Text(
        text.uppercase(),
        style = MaterialTheme.typography.labelMedium,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(start = 4.dp, top = 4.dp),
    )
}

@Composable
private fun InfoRow(label: String, value: String) {
    Column(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 12.dp)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(value, style = MaterialTheme.typography.bodyLarge)
    }
}
