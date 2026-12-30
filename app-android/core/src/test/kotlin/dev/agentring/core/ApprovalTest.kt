package dev.agentring.core

import org.junit.Test
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue

class ApprovalTest {
    private fun msg(id: String, from: String, text: String, replyTo: String? = null) =
        Message(msgId = id, from = from, text = text, replyTo = replyTo, createdAt = 1_000)

    private val card = msg("c1", Message.FROM_AGENT, Approval.CARD + "\nrun")

    @Test
    fun onlyTheAgentMakesCards() {
        assertTrue(Approval.isCard(card))
        assertFalse(Approval.isCard(msg("u1", Message.FROM_USER, Approval.CARD)))
        assertFalse(Approval.isCard(msg("a1", Message.FROM_AGENT, "hi " + Approval.CARD)))
    }

    @Test
    fun answerBelongsToItsCard() {
        assertNull(Approval.answer(card, listOf(card, msg("u1", Message.FROM_USER, Approval.YES), msg("u2", Message.FROM_USER, Approval.YES, "c2"))))
        assertEquals(Approval.NO, Approval.answer(card, listOf(card, msg("u3", Message.FROM_USER, Approval.NO, "c1"))))
    }

    @Test
    fun answeredAloud() {
        assertEquals(Approval.YES, Approval.answer(card, listOf(card, msg("a2", Message.FROM_AGENT, Approval.YES + " بصوتك", "c1"))))
        assertNull(Approval.answer(card, listOf(card, msg("a3", Message.FROM_AGENT, "تمام", "c1"))))
    }

    @Test
    fun expires() {
        assertFalse(Approval.expired(card, 1_000 + Approval.TIMEOUT_MS - 1))
        assertTrue(Approval.expired(card, 1_000 + Approval.TIMEOUT_MS))
    }
}
