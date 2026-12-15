/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.content.Context
import android.net.Uri
import android.provider.DocumentsContract
import android.provider.OpenableColumns
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.zip.ZipInputStream

/** A part of a song: a file Stämma saved, e.g. "02 Vocals 124 BPM.wav". */
class Part(val fileName: String, val uri: Uri) {
    val label: String get() = Library.label(fileName)
}

/** [chords] and [beats]: the chords.json and beats.json Stämma saved with the song, if there are. */
class Song(val name: String, val parts: List<Part>, val chords: Uri? = null, val beats: Uri? = null) {
    /** Identifies the song between sessions (for its cached audio and its mixer settings). */
    val key: String get() = (name + "|" + parts.joinToString("|") { it.uri.toString() }).hashCode().toUInt().toString(16)
    val bpm: Float? get() = Library.bpmOf(name) ?: parts.firstNotNullOfOrNull { Library.bpmOf(it.fileName) }
    /** The song's name without the tempo, which is shown on its own. */
    val title: String get() = name.replace(Library.BPM, "").trim().ifEmpty { name }

    fun toJson() = JSONObject().put("name", name).put("parts", JSONArray().apply {
        parts.forEach { put(JSONObject().put("file", it.fileName).put("uri", it.uri.toString())) }
    }).apply { chords?.let { put("chords", it.toString()) }; beats?.let { put("beats", it.toString()) } }

    companion object {
        fun fromJson(o: JSONObject) = Song(o.getString("name"), o.getJSONArray("parts").let { a ->
            (0 until a.length()).map { a.getJSONObject(it).let { p -> Part(p.getString("file"), Uri.parse(p.getString("uri"))) } }
        }, o.optString("chords").takeIf { it.isNotEmpty() }?.let { Uri.parse(it) },
            o.optString("beats").takeIf { it.isNotEmpty() }?.let { Uri.parse(it) })
    }
}

/**
 * Finds songs saved by Stämma: a song folder, an album folder (one song per folder in it),
 * a zip of either, or audio files picked one by one (also from Google Drive).
 */
object Library {
    const val CHORDS = "chords.json"
    const val BEATS = "beats.json"
    private val AUDIO = setOf("wav", "flac", "mp3", "m4a", "aac", "ogg", "opus")
    val BPM = Regex("""(\d{2,3}(?:\.\d)?) BPM""")

    fun isAudio(name: String) = name.substringAfterLast('.', "").lowercase() in AUDIO

    /** "02 Vocals 124 BPM.wav" -> "Vocals" */
    fun label(fileName: String): String {
        var s = fileName.substringBeforeLast('.')
        s = s.replace(BPM, "").trim()
        s = s.replace(Regex("""^\d{1,2}\s+"""), "").trim()
        return s.ifEmpty { fileName.substringBeforeLast('.') }
    }

    fun bpmOf(name: String): Float? = BPM.find(name)?.groupValues?.get(1)?.toFloatOrNull()

    /** Files picked one by one (zips are opened too). */
    fun fromFiles(ctx: Context, uris: List<Uri>): List<Song> {
        val songs = ArrayList<Song>()
        val parts = ArrayList<Part>()
        var chords: Uri? = null
        var beats: Uri? = null
        for (u in uris) {
            val n = displayName(ctx, u) ?: continue
            when {
                n.lowercase().endsWith(".zip") -> songs += fromZip(ctx, u, n)
                isAudio(n) -> parts += Part(n, u)
                n.equals(CHORDS, true) -> chords = u
                n.equals(BEATS, true) -> beats = u
            }
        }
        if (parts.isNotEmpty()) {
            val name = if (parts.size == 1) parts[0].fileName.substringBeforeLast('.')
            else parts.firstNotNullOfOrNull { BPM.find(it.fileName)?.value }?.let { "Stämma $it" } ?: "Stämma"
            songs += Song(name, parts.sortedBy { it.fileName }, chords, beats)
        }
        return songs
    }

    /** A folder from the system's folder picker: the song in it, or one song per folder in it. */
    fun fromTree(ctx: Context, tree: Uri): List<Song> {
        val rootId = DocumentsContract.getTreeDocumentId(tree)
        val songs = ArrayList<Song>()
        fun walk(docId: String, name: String, depth: Int) {
            val kids = children(ctx, tree, docId)
            val audio = kids.filter { !it.isDir && isAudio(it.name) && !it.name.startsWith(".") }
                .map { Part(it.name, DocumentsContract.buildDocumentUriUsingTree(tree, it.id)) }
            val chords = kids.firstOrNull { !it.isDir && it.name.equals(CHORDS, true) }
                ?.let { DocumentsContract.buildDocumentUriUsingTree(tree, it.id) }
            val beats = kids.firstOrNull { !it.isDir && it.name.equals(BEATS, true) }
                ?.let { DocumentsContract.buildDocumentUriUsingTree(tree, it.id) }
            if (audio.isNotEmpty()) songs += Song(name, audio.sortedBy { it.fileName }, chords, beats)
            if (depth < 2) kids.filter { it.isDir && !it.name.startsWith(".") }.sortedBy { it.name }
                .forEach { walk(it.id, it.name, depth + 1) }
        }
        walk(rootId, docName(ctx, tree, rootId), 0)
        return songs
    }

    /** A zip of a song or an album, unpacked into the app's own storage (it stays there). */
    fun fromZip(ctx: Context, zip: Uri, zipName: String): List<Song> {
        val dir = File(ctx.filesDir, "zips/${System.currentTimeMillis()}").apply { mkdirs() }
        val base = zipName.substringBeforeLast('.')
        val byFolder = LinkedHashMap<String, MutableList<Part>>()
        val chordsIn = HashMap<String, Uri>()
        val beatsIn = HashMap<String, Uri>()
        ctx.contentResolver.openInputStream(zip)!!.use { input ->
            ZipInputStream(input.buffered(1 shl 16)).use { z ->
                while (true) {
                    val e = z.nextEntry ?: break
                    val path = e.name.replace('\\', '/')
                    val name = path.substringAfterLast('/')
                    if (!e.isDirectory && isAudio(name) && !path.contains("..") && !name.startsWith(".")) {
                        val folder = path.substringBeforeLast('/', "")
                        val out = File(dir, path)
                        out.parentFile?.mkdirs()
                        out.outputStream().use { z.copyTo(it, 1 shl 16) }
                        byFolder.getOrPut(folder) { ArrayList() }.add(Part(name, Uri.fromFile(out)))
                    } else if (!e.isDirectory && (name.equals(CHORDS, true) || name.equals(BEATS, true)) && !path.contains("..")) {
                        val folder = path.substringBeforeLast('/', "")
                        val out = File(dir, path)
                        out.parentFile?.mkdirs()
                        out.outputStream().use { z.copyTo(it, 1 shl 16) }
                        if (name.equals(CHORDS, true)) chordsIn[folder] = Uri.fromFile(out) else beatsIn[folder] = Uri.fromFile(out)
                    }
                    z.closeEntry()
                }
            }
        }
        if (byFolder.isEmpty()) dir.deleteRecursively()
        return byFolder.map { (folder, parts) ->
            Song(if (folder.isEmpty()) base else folder.substringAfterLast('/'), parts.sortedBy { it.fileName },
                chordsIn[folder], beatsIn[folder])
        }
    }

    // ---------------- storage helpers ----------------

    private class Doc(val id: String, val name: String, val isDir: Boolean)

    private fun children(ctx: Context, tree: Uri, docId: String): List<Doc> {
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(tree, docId)
        val out = ArrayList<Doc>()
        ctx.contentResolver.query(uri, arrayOf(
            DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME,
            DocumentsContract.Document.COLUMN_MIME_TYPE), null, null, null)?.use { c ->
            while (c.moveToNext()) {
                out += Doc(c.getString(0), c.getString(1) ?: "", c.getString(2) == DocumentsContract.Document.MIME_TYPE_DIR)
            }
        }
        return out
    }

    private fun docName(ctx: Context, tree: Uri, id: String): String {
        val doc = DocumentsContract.buildDocumentUriUsingTree(tree, id)
        ctx.contentResolver.query(doc, arrayOf(DocumentsContract.Document.COLUMN_DISPLAY_NAME), null, null, null)?.use { c ->
            if (c.moveToFirst()) return c.getString(0) ?: "Stämma"
        }
        return id.substringAfterLast('/').substringAfterLast(':')
    }

    fun displayName(ctx: Context, uri: Uri): String? {
        if (uri.scheme == "file") return uri.lastPathSegment
        return try {
            ctx.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) else null
            }
        } catch (_: Exception) { null }
    }
}
