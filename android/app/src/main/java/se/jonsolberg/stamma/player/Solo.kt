/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import org.json.JSONObject

/**
 * Scales to solo with and the chord sheet, the same as in Stämma on the PC (harmony.py):
 * which scales fit the key, the scale over each chord ("Follow the chord"), the fingering
 * positions on the neck, and the chords bar by bar.
 */
data class Scale(val name: String, val root: Int?, val ivs: List<Int>?, val why: String) {
    val follow get() = name == Solo.FOLLOW
}

/** A bar: [start, end) in seconds, and its chords as (chord, first beat, beats). */
data class Bar(val start: Double, val end: Double, val parts: List<Triple<Chord?, Int, Int>>)

/** Beats and beat 1s in seconds, from the beats.json Stämma saves with a song. */
class SongBeats(val beats: DoubleArray, val downbeats: DoubleArray) {
    companion object {
        fun fromJson(text: String): SongBeats? = try {
            val o = JSONObject(text)
            val b = o.getJSONArray("beats")
            val d = o.getJSONArray("downbeats")
            SongBeats(DoubleArray(b.length()) { b.getDouble(it) }, DoubleArray(d.length()) { d.getDouble(it) })
                .takeIf { it.beats.size > 8 }
        } catch (_: Exception) { null }
    }

    /** Beats per bar: how many beats there mostly are from one beat 1 to the next. */
    fun meter(): Int {
        if (downbeats.size < 3) return 4
        val counts = (0 until downbeats.size - 1).map { i ->
            beats.count { it >= downbeats[i] - 0.02 && it < downbeats[i + 1] - 0.02 }
        }.filter { it in 2..7 }
        return counts.groupingBy { it }.eachCount().maxByOrNull { it.value }?.key ?: 4
    }

    /** The beats from the first beat 1 on (to start the bars there). */
    fun fromFirstDownbeat(): DoubleArray {
        val d0 = downbeats.firstOrNull() ?: return beats
        val i = beats.indexOfFirst { kotlin.math.abs(it - d0) < 0.07 }
        return if (i <= 0) beats else beats.copyOfRange(i, beats.size)
    }
}

object Solo {
    const val FOLLOW = "follow the chord"
    val SCALES: Map<String, List<Int>> = linkedMapOf(
        "minor pentatonic" to listOf(0, 3, 5, 7, 10),
        "blues scale" to listOf(0, 3, 5, 6, 7, 10),
        "major pentatonic" to listOf(0, 2, 4, 7, 9),
        "major scale" to listOf(0, 2, 4, 5, 7, 9, 11),
        "mixolydian" to listOf(0, 2, 4, 5, 7, 9, 10),
        "natural minor" to listOf(0, 2, 3, 5, 7, 8, 10),
        "dorian" to listOf(0, 2, 3, 5, 7, 9, 10),
        "major blues" to listOf(0, 2, 3, 4, 7, 9),
        "harmonic minor" to listOf(0, 2, 3, 5, 7, 8, 11),
        "phrygian" to listOf(0, 1, 3, 5, 7, 8, 10),
        "lydian" to listOf(0, 2, 4, 6, 7, 9, 11),
        "locrian" to listOf(0, 1, 3, 5, 6, 8, 10),
        "phrygian dominant" to listOf(0, 1, 4, 5, 7, 8, 10))
    val MINOR_SCALES = setOf("minor pentatonic", "blues scale", "natural minor", "dorian", "harmonic minor")
    private val MODES = listOf("major scale", "dorian", "phrygian", "lydian", "mixolydian", "natural minor", "locrian")
    private val DOMINANT = setOf("7", "9", "11", "13", "7sus4")
    private val TONES = mapOf(
        "" to listOf(0, 4, 7), "m" to listOf(0, 3, 7), "7" to listOf(0, 4, 7, 10), "maj7" to listOf(0, 4, 7, 11),
        "m7" to listOf(0, 3, 7, 10), "dim" to listOf(0, 3, 6), "aug" to listOf(0, 4, 8), "sus4" to listOf(0, 5, 7),
        "sus2" to listOf(0, 2, 7), "7sus4" to listOf(0, 5, 7, 10), "9" to listOf(0, 4, 7, 10, 2),
        "maj9" to listOf(0, 4, 7, 11, 2), "m9" to listOf(0, 3, 7, 10, 2), "11" to listOf(0, 4, 7, 10, 5),
        "13" to listOf(0, 4, 7, 10, 9), "dim7" to listOf(0, 3, 6, 9), "m7♭5" to listOf(0, 3, 6, 10),
        "6" to listOf(0, 4, 7, 9), "m6" to listOf(0, 3, 7, 9), "m(maj7)" to listOf(0, 3, 7, 11), "5" to listOf(0, 7))

    private val SV_NAMES = mapOf(
        "minor pentatonic" to "mollpentatonisk", "blues scale" to "bluesskala", "major pentatonic" to "durpentatonisk",
        "major scale" to "durskala", "mixolydian" to "mixolydisk", "natural minor" to "naturlig moll",
        "dorian" to "dorisk", "major blues" to "durblues", "harmonic minor" to "harmonisk moll",
        "phrygian" to "frygisk", "lydian" to "lydisk", "locrian" to "lokrisk",
        "phrygian dominant" to "frygisk dominant", "chord notes" to "ackordtoner", FOLLOW to "Följ ackordet")

    fun scaleName(name: String, sv: Boolean) = if (sv) SV_NAMES[name] ?: name
        else if (name == FOLLOW) "Follow the chord" else name

    private fun why(en: String, sv: String, swedish: Boolean) = if (swedish) sv else en

    /** The chord's notes as intervals from the root, as written (the root first). */
    fun intervals(c: Chord): List<Int> {
        val fam = Harmony.family(c.sfx)
        return TONES[c.sfx] ?: if (fam == 'm') listOf(0, 3, 7) else if (fam == 'd') listOf(0, 3, 6) else listOf(0, 4, 7)
    }

    fun chordTones(c: Chord?): Set<Int> {
        if (c == null) return emptySet()
        val fam = Harmony.family(c.sfx)
        val iv = TONES[c.sfx] ?: if (fam == 'm') listOf(0, 3, 7) else if (fam == 'd') listOf(0, 3, 6) else listOf(0, 4, 7)
        val out = iv.map { (c.root + it) % 12 }.toMutableSet()
        c.bass?.let { out.add(it % 12) }
        return out
    }

    private fun isBlues(tl: List<ChordSeg>, tonic: Int): Boolean {
        var total = 0.0; var dom = 0.0; var home = 0.0
        for (s in tl) {
            val c = s.chord ?: continue
            val len = s.end - s.start
            if (len <= 0) continue
            total += len
            val iv = (c.root - tonic + 12) % 12
            if (c.sfx in DOMINANT && iv in setOf(0, 5, 7)) {
                dom += len
                if (iv == 0) home += len
            }
        }
        return total > 0 && dom / total >= 0.35 && home > 0
    }

    /** Scales to solo with in the key, best first; the last one is Follow the chord. */
    fun soloScales(tl: List<ChordSeg>, tonic: Int, minor: Boolean, sv: Boolean): List<Scale> {
        fun s(n: String, en: String, svw: String, root: Int = tonic) = Scale(n, root, SCALES[n], why(en, svw, sv))
        val follow = Scale(FOLLOW, null, null, why(
            "a scale for each chord as it comes: mixolydian over a 7th chord, the key's own mode over the others",
            "en skala för varje ackord när det kommer: mixolydisk över ett sjuackord, tonartens egen modus över de andra", sv))
        fun has(iv: Int, fam: Char) = tl.any { it.chord != null && (it.chord.root - tonic + 12) % 12 == iv && Harmony.family(it.chord.sfx) == fam }
        if (minor) {
            val out = mutableListOf(
                s("minor pentatonic", "the safe choice: five notes that fit every chord in a minor key",
                    "det säkra valet: fem toner som passar alla ackord i en molltonart"),
                s("blues scale", "minor pentatonic with the ♭5 blue note for a bluesy edge",
                    "mollpentatonisk med blå tonen ♭5 för en bluesig kant"),
                s("natural minor", "all seven notes of the key, for melodic lines",
                    "tonartens alla sju toner, för melodiska linjer"))
            if (has(7, 'M')) out += s("harmonic minor", "the raised 7th fits the major V chord heard in the song",
                "den höjda sjuan passar durackordet på V som hörs i låten")
            if (has(5, 'M')) out += s("dorian", "the major 6th fits the major IV chord heard in the song",
                "den stora sexten passar durackordet på IV som hörs i låten")
            return out + follow
        }
        if (isBlues(tl, tonic)) return listOf(
            s("minor pentatonic", "the classic blues and rock sound over all the chords",
                "det klassiska blues- och rockljudet över alla ackord"),
            s("blues scale", "add the ♭5 blue note, as a passing note", "lägg till blå tonen ♭5, som en genomgångston"),
            s("major pentatonic", "sweeter, country or Allman Brothers style; mix it with the minor",
                "sötare, country eller Allman Brothers; blanda den med moll"),
            s("major blues", "major pentatonic with the ♭3 to slide into the 3rd: the country blues sound",
                "durpentatonisk med ♭3 att glida upp till tersen: countrybluesens ljud"),
            s("mixolydian", "the notes of the I7 chord's own scale", "tonerna i I7-ackordets egen skala"),
            follow)
        return listOf(
            s("major pentatonic", "the safe choice: five notes that fit every chord in a major key",
                "det säkra valet: fem toner som passar alla ackord i en durtonart"),
            s("major scale", "all seven notes of the key, for melodic lines", "tonartens alla sju toner, för melodiska linjer"),
            s("minor pentatonic", "the relative minor's pentatonic: same notes, new starting point",
                "parallelltonartens pentatoniska: samma toner, ny startpunkt", (tonic + 9) % 12),
            follow)
    }

    /** The scale to play over one chord: (name, root, intervals), or null. */
    fun chordScale(c: Chord?, tonic: Int?, minor: Boolean): Triple<String, Int, List<Int>>? {
        if (c == null) return null
        val r = c.root
        val fam = Harmony.family(c.sfx)
        if (tonic != null && minor && (r - tonic + 12) % 12 == 7 && fam == 'M')
            return Triple("phrygian dominant", r, SCALES.getValue("phrygian dominant"))
        if (c.sfx in DOMINANT) return Triple("mixolydian", r, SCALES.getValue("mixolydian"))
        if (fam == 'd' || fam == 'a') {
            val tones = chordTones(Chord(r, c.sfx)).map { (it - r + 12) % 12 }.toSortedSet().toList()
            return Triple("chord notes", r, tones)
        }
        var notes = emptySet<Int>()
        if (tonic != null) {
            val majorRoot = if (minor) (tonic + 3) % 12 else tonic
            val major = SCALES.getValue("major scale")
            notes = major.map { (majorRoot + it) % 12 }.toSet()
            if (notes.containsAll(chordTones(Chord(r, c.sfx)))) {
                val step = major.indexOf((r - majorRoot + 12) % 12)
                if (step >= 0) return Triple(MODES[step], r, SCALES.getValue(MODES[step]))
            }
        }
        if (fam == 'm') return Triple("dorian", r, SCALES.getValue("dorian"))
        if (tonic != null && (r + 6) % 12 in notes) return Triple("lydian", r, SCALES.getValue("lydian"))
        return Triple("major scale", r, SCALES.getValue("major scale"))
    }

    /** The chords without the very short ones (a chord shorter than minLen joins its neighbours). */
    fun simplify(tl: List<ChordSeg>, minLen: Double): List<ChordSeg> {
        val segs = tl.filter { it.end > it.start }.map { doubleArrayOf(it.start, it.end) to it.chord }.toMutableList()
        while (segs.size >= 2) {
            var best = -1; var bestLen = minLen
            for (i in segs.indices) {
                val len = segs[i].first[1] - segs[i].first[0]
                if (len < bestLen) { bestLen = len; best = i }
            }
            if (best < 0) break
            val i = best
            val prev = if (i > 0) segs[i - 1] else null
            val next = if (i + 1 < segs.size) segs[i + 1] else null
            if (prev != null && next != null && prev.second == next.second) {
                prev.first[1] = next.first[1]
                segs.removeAt(i); segs.removeAt(i)
            } else if (prev != null && (next == null || prev.first[1] - prev.first[0] >= next.first[1] - next.first[0])) {
                prev.first[1] = segs[i].first[1]; segs.removeAt(i)
            } else if (next != null) {
                next.first[0] = segs[i].first[0]; segs.removeAt(i)
            } else break
        }
        val out = mutableListOf<ChordSeg>()
        for ((t, c) in segs) {
            val last = out.lastOrNull()
            if (last != null && last.chord == c && kotlin.math.abs(last.end - t[0]) < 1e-3) out[out.size - 1] = ChordSeg(last.start, t[1], c)
            else out += ChordSeg(t[0], t[1], c)
        }
        return out
    }

    /** The chords bar by bar; beats[0] is beat 1 of a bar. Each beat gets the chord heard most in it. */
    fun bars(tl: List<ChordSeg>, beats: DoubleArray, meter: Int): List<Bar> {
        val perBeat = ArrayList<Chord?>()
        var j = 0
        for (i in 0 until beats.size - 1) {
            val a = beats[i]; val b = beats[i + 1]
            while (j < tl.size && tl[j].end <= a) j++
            var best: Chord? = null; var most = 0.0
            var k = j
            while (k < tl.size && tl[k].start < b) {
                val ov = minOf(b, tl[k].end) - maxOf(a, tl[k].start)
                if (ov > most && tl[k].chord != null) { best = tl[k].chord; most = ov }
                k++
            }
            perBeat += best
        }
        val out = ArrayList<Bar>()
        var s = 0
        while (s < perBeat.size) {
            val chunk = perBeat.subList(s, minOf(s + meter, perBeat.size))
            val runs = ArrayList<Triple<Chord?, Int, Int>>()
            chunk.forEachIndexed { n, c ->
                val last = runs.lastOrNull()
                if (last != null && last.first == c) runs[runs.size - 1] = Triple(c, last.second, last.third + 1)
                else runs += Triple(c, n, 1)
            }
            out += Bar(beats[s], beats[minOf(s + meter, beats.size - 1)], runs)
            s += meter
        }
        return out
    }

    // -- the neck -------------------------------------------------------------------------------

    val OPEN_MIDI = intArrayOf(40, 45, 50, 55, 59, 64)  // low E to high e

    /** Fingering positions: five-note scales two notes per string, seven-note three per string.
     *  Position 1 starts on the root on the low E string. Each: (string 0 = low E, fret). */
    fun scalePositions(root: Int, ivsIn: List<Int>, maxFret: Int = 17): List<List<Pair<Int, Int>>> {
        val ivs = ivsIn.toSortedSet().toList()
        val n = ivs.size
        if (n != 5 && n != 7) return emptyList()
        val per = if (n == 5) 2 else 3
        val out = ArrayList<List<Pair<Int, Int>>>()
        for (k in 0 until n) {
            val pc = (root + ivs[k]) % 12
            val f0 = ((pc - OPEN_MIDI[0]) % 12 + 12) % 12
            var notes = ArrayList<Pair<Int, Int>>()
            var deg = k; var octave = 0
            var midi = OPEN_MIDI[0] + f0
            for (s in 0 until 6) repeat(per) {
                notes += s to (midi - OPEN_MIDI[s])
                deg++
                if (deg == n) { deg = 0; octave++ }
                midi = OPEN_MIDI[0] + f0 - ivs[k] + ivs[deg] + 12 * octave
            }
            val frets = notes.map { it.second }
            if (frets.min() < 0) notes = ArrayList(notes.map { it.first to it.second + 12 })
            else if (frets.max() > maxFret && frets.min() >= 12) notes = ArrayList(notes.map { it.first to it.second - 12 })
            if (out.isNotEmpty()) {
                val first = out[0].minOf { it.second }
                if (notes.minOf { it.second } < first && notes.maxOf { it.second } + 12 <= maxFret)
                    notes = ArrayList(notes.map { it.first to it.second + 12 })
            }
            out += notes
        }
        return out
    }

    /** The blue note (♭5, or ♭3 in the major blues) inside a pentatonic position. */
    fun bluesExtra(root: Int, position: List<Pair<Int, Int>>, iv: Int): List<Pair<Int, Int>> {
        val lo = position.minOf { it.second }; val hi = position.maxOf { it.second }
        val pc = (root + iv) % 12
        return (0 until 6).flatMap { s -> (lo..hi).filter { (OPEN_MIDI[s] + it) % 12 == pc }.map { s to it } }
    }

    private val FLAT_MAJOR = setOf(5, 10, 3, 8, 1)

    /** Note names as the key writes them: sharps in sharp keys, flats in flat keys. */
    fun noteSpell(tonic: Int, minor: Boolean): Array<String> {
        val maj = if (minor) (tonic + 3) % 12 else tonic
        return if (maj in FLAT_MAJOR) Harmony.FLAT else if (maj == 0) Harmony.MIXED else Harmony.SHARP
    }

    private const val LETTERS = "CDEFGAB"
    private val NATURAL = mapOf('C' to 0, 'D' to 2, 'E' to 4, 'F' to 5, 'G' to 7, 'A' to 9, 'B' to 11)
    private val DEGREES = mapOf(
        listOf(0, 2, 4, 7, 9) to listOf(1, 2, 3, 5, 6),
        listOf(0, 3, 5, 7, 10) to listOf(1, 3, 4, 5, 7),
        listOf(0, 3, 5, 6, 7, 10) to listOf(1, 3, 4, 5, 5, 7),
        listOf(0, 2, 3, 4, 7, 9) to listOf(1, 2, 3, 3, 5, 6))

    /** Note names with the scale's notes spelled as theory writes them (each letter once in a
     *  seven-note scale, the blue note as a flat 5); the other notes keep their names from base. */
    fun scaleNames(root: Int, ivsIn: List<Int>, base: Array<String>): Array<String> {
        val ivs = ivsIn.toSortedSet().toList()
        val degrees = DEGREES[ivs] ?: if (ivs.size == 7) (1..7).toList() else null
        val out = base.copyOf()
        if (degrees == null) return out
        val letter = base[root % 12][0]
        for ((iv, dg) in ivs.zip(degrees)) {
            if (ivs == listOf(0, 3, 5, 6, 7, 10) && iv == 7) continue
            val l = LETTERS[(LETTERS.indexOf(letter) + dg - 1) % 7]
            val pc = (root + iv) % 12
            val diff = ((pc - NATURAL.getValue(l)) % 12 + 12) % 12
            val acc = when (diff) { 0 -> ""; 1 -> "♯"; 2 -> "𝄪"; 11 -> "♭"; 10 -> "𝄫"; else -> null }
            if (acc != null) out[pc] = l + acc
        }
        return out
    }
}

/** A piano voicing of a chord, and a small keyboard to show it on (as in Stämma on the PC). */
object Piano {
    const val LOW = 48   // C3
    const val HIGH = 76  // E5

    /** MIDI notes, low to high: the bass (the root, or a slash chord's bass) in the left hand from C3
     *  to B3, the chord in the right hand in close position around middle C. With prev, the right
     *  hand takes the inversion that moves least from it; else the one nearest F♯4. */
    fun voicing(c: Chord?, prev: List<Int>? = null): List<Int>? {
        if (c == null) return null
        val iv = Solo.intervals(c).toMutableList()
        if (iv.size > 4 && 7 in iv) iv.remove(7)
        val pcs = ArrayList<Int>()
        for (i in iv) { val pc = (c.root + i) % 12; if (pc !in pcs) pcs += pc }
        val bass = 48 + ((c.bass ?: c.root) % 12)
        var best: Pair<Double, List<Int>>? = null
        for (k in pcs.indices) {
            val order = pcs.subList(k, pcs.size) + pcs.subList(0, k)
            for (low in 55..64) {
                if (low % 12 != order[0]) continue
                val notes = arrayListOf(low)
                for (pc in order.drop(1)) { var n = notes.last() + 1; while (n % 12 != pc) n++; notes += n }
                var cost = if (prev != null && prev.size > 1) {
                    val rh = prev.drop(1)
                    notes.sumOf { n -> rh.minOf { kotlin.math.abs(n - it) }.toDouble() } + kotlin.math.abs(notes.size - rh.size)
                } else kotlin.math.abs(notes.average() - 66.0)
                cost += maxOf(0, notes.last() - 77) * 3.0
                if (best == null || cost < best.first) best = cost to notes
            }
        }
        return listOf(bass) + (best?.second ?: emptyList())
    }

    private fun white(n: Int) = n % 12 in intArrayOf(0, 2, 4, 5, 7, 9, 11)

    /** The keyboard in [left, top, w, h]: the bass note blue, the right hand's notes in accent. */
    fun draw(c: Canvas, p: Paint, left: Float, top: Float, w: Float, h: Float, notes: List<Int>?,
             accent: Int, d: Float) {
        val whites = (LOW..HIGH).filter { white(it) }
        val kw = w / whites.size
        val rects = HashMap<Int, RectF>()
        whites.forEachIndexed { i, n -> rects[n] = RectF(left + i * kw, top, left + (i + 1) * kw, top + h) }
        for (n in LOW..HIGH) if (!white(n)) {
            val l = rects[n - 1]!!
            rects[n] = RectF(l.right - kw * 0.32f, top, l.right + kw * 0.32f, top + h * 0.6f)
        }
        p.style = Paint.Style.FILL
        for (n in whites) { p.color = 0xFFD9DCE2.toInt(); c.drawRect(rects[n]!!, p) }
        p.style = Paint.Style.STROKE; p.strokeWidth = 0.6f * d; p.color = 0xFF9AA0AA.toInt()
        for (n in whites) c.drawRect(rects[n]!!, p)
        p.style = Paint.Style.FILL; p.color = 0xFF1A1D23.toInt()
        for ((n, r) in rects) if (!white(n)) c.drawRect(r, p)
        if (notes.isNullOrEmpty()) return
        val rad = kw * 0.38f
        for ((k, n) in notes.withIndex()) {
            val r = rects[n] ?: continue
            p.color = if (k == 0) 0xFF5AA9F0.toInt() else accent
            c.drawCircle(r.centerX(), r.bottom - rad - (if (white(n)) 3 else 2) * d * 0.6f, rad, p)
        }
    }
}

/** A part of a song: from bar `first`, `count` bars; kind Intro, Verse, Chorus, Pre-chorus,
 *  Bridge, Instrumental or Outro; num counts the verses and choruses. */
data class Section(val first: Int, val count: Int, val kind: String, val num: Int)

/** The parts of a song from where its chords repeat – as Stämma on the PC finds them. */
object Sections {
    private val SV = mapOf("Intro" to "Intro", "Verse" to "Vers", "Chorus" to "Refräng", "Pre-chorus" to "Brygga",
        "Bridge" to "Stick", "Instrumental" to "Instrumentalt", "Outro" to "Outro", "Part" to "Del")

    fun name(s: Section, sv: Boolean): String {
        val n = if (sv) SV[s.kind] ?: s.kind else s.kind
        return if (s.num > 0) "$n ${s.num}" else n
    }

    private fun basic(c: Chord?): Chord? = c?.let {
        Chord(it.root, when (Harmony.family(it.sfx)) { 'm' -> "m"; 'd' -> "dim"; 'a' -> "aug"; else -> "" }, null)
    }

    private fun same(p: List<List<Chord?>>, q: List<List<Chord?>>): Boolean {
        if (p.size != q.size || p.isEmpty()) return false
        return p.indices.count { p[it] == q[it] } >= 0.75 * p.size
    }

    fun find(bars: List<Bar>, phrase: Int = 4): List<Section> {
        val toks = bars.map { b -> b.parts.mapNotNull { basic(it.first) }.map { it as Chord? } }
        val n = toks.size
        if (n < phrase * 2) return if (n > 0) listOf(Section(0, n, "Verse", 1)) else emptyList()
        var lead = 0
        while (lead < n && toks[lead].isEmpty()) lead++
        var bestScore = -1; var start = lead
        for (off in lead until minOf(lead + phrase, n)) {
            val ph = (off until n - phrase + 1 step phrase).map { toks.subList(it, it + phrase) }
            var score = 0
            for (i in ph.indices) for (j in i + 1 until ph.size) if (ph[i] == ph[j]) score++
            if (score > bestScore) { bestScore = score; start = off }
        }
        val starts = (start until n step phrase).toList()
        val phrases = starts.map { toks.subList(it, minOf(it + phrase, n)) }
        val reps = ArrayList<List<List<Chord?>>>()
        val ids = phrases.map { p ->
            val k = reps.indexOfFirst { same(p, it) }
            if (k >= 0) k else { reps += p; reps.size - 1 }
        }
        // runs: [letters, first phrase, count]
        data class Run(var letters: List<Int>, val first: Int, var count: Int)
        val runs = ArrayList<Run>()
        ids.forEachIndexed { i, k ->
            val last = runs.lastOrNull()
            if (last != null && last.letters == listOf(k) && phrases[i].size == phrase) last.count++
            else runs += Run(listOf(k), i, 1)
        }
        var merged = true
        while (merged && runs.size > 2) {
            merged = false
            val sig = runs.map { it.letters }
            for (a in sig.toSet()) {
                val pos = sig.indices.filter { sig[it] == a }
                if (pos.size < 2 || pos.last() == sig.size - 1) continue
                if (pos.any { runs[it].count > runs[it].letters.size || runs[it + 1].count > runs[it + 1].letters.size ||
                            runs[it].letters.size + runs[it + 1].letters.size > 4 }) continue
                val nxt = pos.map { sig[it + 1] }.toSet()
                if (nxt.size != 1) continue
                val b = nxt.first()
                if (b == a || sig.indices.filter { sig[it] == b } != pos.map { it + 1 }) continue
                for (i in pos.reversed()) {
                    runs[i] = Run(runs[i].letters + runs[i + 1].letters, runs[i].first, runs[i].count + runs[i + 1].count)
                    runs.removeAt(i + 1)
                }
                merged = true
                break
            }
        }
        data class Part(val b0: Int, val nb: Int, val sig: List<Int>?)
        val parts = ArrayList<Part>()
        for (r in runs) {
            val b0 = starts[r.first]
            val b1 = if (r.first + r.count < starts.size) starts[r.first + r.count] else n
            parts += Part(b0, b1 - b0, r.letters)
        }
        if (start > 0) parts.add(0, Part(0, start, null))
        val seen = parts.groupBy { it.sig }
        var repeated = parts.mapNotNull { it.sig }.distinct().filter { (seen[it]?.size ?: 0) > 1 }
        if (repeated.isEmpty()) {  // one pattern over and over (a loop, a blues): verses
            val long = parts.filter { it.sig != null && it.nb >= 2 * phrase }
            if (long.isNotEmpty()) repeated = listOf(long.maxByOrNull { p -> seen[p.sig]!!.sumOf { it.nb } }!!.sig!!)
        }
        val names = HashMap<List<Int>, String>()
        if (repeated.isNotEmpty()) {
            names[repeated[0]] = "Verse"
            if (repeated.size > 1) names[repeated[1]] = "Chorus"
            for (s in repeated.drop(2)) {
                val between = seen[s]!!.all { p ->
                    val i = parts.indexOf(p)
                    i > 0 && i < parts.size - 1 && names[parts[i - 1].sig] == "Verse" && names[parts[i + 1].sig] == "Chorus"
                }
                names[s] = if (between) "Pre-chorus" else "Part"
            }
        }
        val out = ArrayList<Section>()
        val count = HashMap<String, Int>()
        parts.forEachIndexed { i, p ->
            val kind = p.sig?.let { names[it] } ?: if (i == 0) "Intro" else if (i == parts.size - 1) "Outro" else "Bridge"
            val last = out.lastOrNull()
            if (last != null && last.kind == kind && kind in setOf("Intro", "Outro", "Instrumental", "Bridge")) {
                out[out.size - 1] = Section(last.first, last.count + p.nb, kind, 0)
            } else {
                var num = 0
                if (kind == "Verse" || kind == "Chorus") { num = (count[kind] ?: 0) + 1; count[kind] = num }
                out += Section(p.b0, p.nb, kind, num)
            }
        }
        return out
    }
}
