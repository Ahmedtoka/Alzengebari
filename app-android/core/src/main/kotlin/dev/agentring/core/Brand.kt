package dev.agentring.core

/** The interface is in English, so the assistant's Arabic name from the server is shown as its English one. */
fun shownName(name: String): String = if (name.trim() == "الزنجباري") "Alzengebari" else name
