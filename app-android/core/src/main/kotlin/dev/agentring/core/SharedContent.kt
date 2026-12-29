package dev.agentring.core

/** Files and text shared to or from the assistant. The format matches runner/src/alzengebari_runner/files.py. */
object SharedContent {
    data class FileRef(val id: String, val name: String)
    data class Parsed(val files: List<FileRef>, val text: String)

    const val SHARED_TEXT = "📋 نص متشارك:"
    const val MAX_FILES = 10
    const val MAX_FILE_BYTES = 25 * 1024 * 1024
    /** Longer shared text goes as a file: a message holds 4000 characters. */
    const val MAX_INLINE_TEXT = 1500
    const val MAX_WORDS = 500
    private val FILE_LINE = Regex("📎 (file_[0-9A-HJKMNP-TV-Z]{26}) (.+)")

    fun parse(text: String): Parsed {
        val lines = text.split("\n")
        val files = lines.asSequence().take(MAX_FILES).map { FILE_LINE.matchEntire(it.trim()) }
            .takeWhile { it != null }.map { FileRef(it!!.groupValues[1], it.groupValues[2]) }.toList()
        return Parsed(files, lines.drop(files.size).joinToString("\n").trim())
    }

    fun compose(files: List<FileRef>, words: String, sharedText: String): String = buildString {
        files.forEach { append("📎 ").append(it.id).append(' ').append(it.name).append('\n') }
        append(words.trim())
        if (sharedText.isNotBlank()) append("\n\n").append(SHARED_TEXT).append('\n').append(sharedText.trim())
    }.trim()

    /** One readable text, for notifications. */
    fun display(text: String): String = parse(text).let { p ->
        (p.files.map { "📎 ${it.name}" } + p.text).filter { it.isNotEmpty() }.joinToString("\n")
    }

    /** A plain file name for the phone's storage. */
    fun safeName(name: String): String =
        name.replace(Regex("[\\p{Cntrl}\\p{Cf}/\\\\:*?\"<>|]"), "_").trim(' ', '.').takeLast(100).ifEmpty { "file" }
}
