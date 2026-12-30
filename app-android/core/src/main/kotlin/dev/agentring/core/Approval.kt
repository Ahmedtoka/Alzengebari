package dev.agentring.core

/** Approval cards from the runner. The strings match runner/src/alzengebari_runner/approvals.py. */
object Approval {
    const val CARD = "🔐 محتاج موافقتك"
    const val YES = "✅ موافق"
    const val NO = "❌ لأ"
    const val TIMEOUT_MS = 600_000L

    fun isCard(m: Message): Boolean = m.fromAgent && m.text.startsWith(CARD)

    fun expired(card: Message, now: Long): Boolean = now - card.createdAt >= TIMEOUT_MS

    /** The first answer to this card, or null while it is open. The runner writes the one the user gave aloud in a call. */
    fun answer(card: Message, messages: List<Message>): String? =
        messages.firstNotNullOfOrNull { m ->
            if (m.replyTo != card.msgId) null
            else listOf(YES, NO).firstOrNull { if (m.fromAgent) m.text.startsWith(it) else m.text == it }
        }
}
