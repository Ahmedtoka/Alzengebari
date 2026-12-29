package dev.agentring.core

import org.junit.Test
import org.junit.Assert.assertEquals

class SharedContentTest {
    private val f = SharedContent.FileRef("file_01MB1X4RPA2EJ3360S71WS1MEP", "a b.pdf")

    @Test fun roundTrip() {
        val m = SharedContent.compose(listOf(f, f.copy(name = "c.jpg")), " لخصه ", "سلام")
        assertEquals("📎 ${f.id} a b.pdf\n📎 ${f.id} c.jpg\nلخصه\n\n📋 نص متشارك:\nسلام", m)
        assertEquals(listOf(f, f.copy(name = "c.jpg")), SharedContent.parse(m).files)
        assertEquals("📎 a b.pdf\n📎 c.jpg\nلخصه\n\n📋 نص متشارك:\nسلام", SharedContent.display(m))
        assertEquals("📋 نص متشارك:\nسلام", SharedContent.compose(emptyList(), "", "سلام"))
    }

    @Test fun plainMessagesStayAsTheyAre() {
        for (t in listOf("hi", "📎 no file", "hi\n📎 ${f.id} x")) {
            assertEquals(SharedContent.Parsed(emptyList(), t), SharedContent.parse(t))
        }
    }

    @Test fun namesNeverLeaveTheFolder() {
        assertEquals("_.._x.txt", SharedContent.safeName("../../x.txt"))
        assertEquals("file", SharedContent.safeName(".."))
        assertEquals("فاتورة.pdf", SharedContent.safeName("فاتورة.pdf"))
    }
}
