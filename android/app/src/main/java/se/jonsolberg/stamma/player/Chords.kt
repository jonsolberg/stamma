/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 *
 * Chords and key: names and key finding from Plektrum's theory and Stämma's harmony.py,
 * the chords.json that Stämma saves with a song, and a chord finder (Plektrum's Listen,
 * as Stämma uses it live) for songs that don't have one.
 */
package se.jonsolberg.stamma.player

import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/** A chord: root and bass as pitch classes (0 = C), and its suffix as shown ("m7", "sus4"). */
data class Chord(val root: Int, val sfx: String, val bass: Int? = null)

/** A chord from [start] to [end] seconds (chord null: no chord). */
data class ChordSeg(val start: Double, val end: Double, val chord: Chord?)

data class KeySeg(val start: Double, val tonic: Int, val minor: Boolean)

class SongChords(val chords: List<ChordSeg>, val keys: List<KeySeg>, val fromAi: Boolean) {
    fun keyAt(t: Double): KeySeg? = keys.lastOrNull { it.start <= t } ?: keys.firstOrNull()

    /** The chord sounding at [t] and the next different one. */
    fun at(t: Double): Pair<ChordSeg?, ChordSeg?> {
        var cur: ChordSeg? = null
        for (s in chords) {
            if (s.chord == null) continue
            if (s.start <= t && t < s.end) cur = s
            else if (s.start > t && s.chord != cur?.chord) return cur to s
        }
        return cur to null
    }

    /** The same format as Stämma's chords.json (ChordNet's labels). */
    fun toJson(): String = JSONObject()
        .put("format", 1)
        .put("model", if (fromAi) "ChordNet" else "Stämma Player chord finder")
        .put("chords", JSONArray().apply {
            chords.forEach { put(JSONArray().put(it.start).put(it.end).put(Harmony.label(it.chord))) }
        })
        .put("keys", JSONArray().apply {
            keys.forEach { put(JSONArray().put(it.start).put(Harmony.PC_NAMES[it.tonic]).put(if (it.minor) "minor" else "major")) }
        }).toString()

    companion object {
        fun fromJson(text: String): SongChords? = try {
            val o = JSONObject(text)
            if (o.optInt("format") != 1) null else {
                val c = o.getJSONArray("chords")
                val chords = (0 until c.length()).map { i ->
                    val a = c.getJSONArray(i)
                    ChordSeg(a.getDouble(0), a.getDouble(1), Harmony.parse(a.getString(2)))
                }
                val k = o.optJSONArray("keys") ?: JSONArray()
                val keys = (0 until k.length()).mapNotNull { i ->
                    val a = k.getJSONArray(i)
                    Harmony.PC[a.getString(1)]?.let { KeySeg(a.getDouble(0), it, a.getString(2) == "minor") }
                }
                SongChords(chords, keys, o.optString("model").startsWith("ChordNet"))
            }
        } catch (_: Exception) { null }
    }
}

object Harmony {
    val SHARP = arrayOf("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
    val FLAT = arrayOf("C", "D♭", "D", "E♭", "E", "F", "G♭", "G", "A♭", "A", "B♭", "B")
    val MIXED = arrayOf("C", "C♯", "D", "E♭", "E", "F", "F♯", "G", "G♯", "A", "B♭", "B")  // as Swedish chord sheets write them
    val PC_NAMES = arrayOf("C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B")
    val PC: Map<String, Int> = PC_NAMES.withIndex().associate { it.value to it.index } +
        mapOf("Db" to 1, "D#" to 3, "Gb" to 6, "G#" to 8, "A#" to 10, "Cb" to 11, "Fb" to 4, "E#" to 5, "B#" to 0)

    /** ChordNet's chord kinds -> (suffix shown, family: M major, m minor, d diminished, s suspended, a augmented). */
    private val KINDS = mapOf(
        "maj" to ("" to 'M'), "min" to ("m" to 'm'), "7" to ("7" to 'M'), "maj7" to ("maj7" to 'M'),
        "min7" to ("m7" to 'm'), "dim" to ("dim" to 'd'), "aug" to ("aug" to 'a'), "sus4" to ("sus4" to 's'),
        "sus2" to ("sus2" to 's'), "sus4(b7)" to ("7sus4" to 's'), "9" to ("9" to 'M'), "maj9" to ("maj9" to 'M'),
        "min9" to ("m9" to 'm'), "11" to ("11" to 'M'), "13" to ("13" to 'M'), "dim7" to ("dim7" to 'd'),
        "hdim7" to ("m7♭5" to 'd'), "maj6" to ("6" to 'M'), "min6" to ("m6" to 'm'),
        "minmaj7" to ("m(maj7)" to 'm'), "5" to ("5" to 's'))
    private val FAMILY: Map<String, Char> = KINDS.values.associate { it.first to it.second }
    private val KIND_OF: Map<String, String> = KINDS.entries.associate { it.value.first to it.key }
    private val BASS_IV = mapOf("1" to 0, "b2" to 1, "2" to 2, "b3" to 3, "3" to 4, "4" to 5, "#4" to 6, "b5" to 6,
        "5" to 7, "#5" to 8, "b6" to 8, "6" to 9, "bb7" to 9, "b7" to 10, "7" to 11)
    private val IV_NAME = arrayOf("1", "b2", "2", "b3", "3", "4", "#4", "5", "#5", "6", "b7", "7")

    fun family(sfx: String) = FAMILY[sfx] ?: 'M'

    /** 'A:min7', 'C:maj/3' -> Chord; 'N' -> null. */
    fun parse(label: String): Chord? {
        if (label.isEmpty() || label == "N" || label == "X") return null
        val root = label.substringBefore(':')
        var kind = if (':' in label) label.substringAfter(':') else "maj"
        val bass = if ('/' in kind) kind.substringAfter('/') else null
        kind = kind.substringBefore('/')
        val r = PC[root] ?: return null
        val sfx = KINDS[kind]?.first ?: kind
        val b = bass?.let { BASS_IV[it] }?.takeIf { it != 0 }?.let { (r + it) % 12 }
        return Chord(r, sfx, b)
    }

    /** Chord -> ChordNet's label, for chords.json. */
    fun label(c: Chord?): String {
        if (c == null) return "N"
        val s = PC_NAMES[c.root] + ":" + (KIND_OF[c.sfx] ?: c.sfx)
        return if (c.bass != null && c.bass != c.root) s + "/" + IV_NAME[(c.bass - c.root + 12) % 12] else s
    }

    /** The same names for the black keys in every key (C♯, E♭, F♯, G♯, B♭), so a chord keeps its name. */
    @Suppress("UNUSED_PARAMETER")
    fun keySpell(tonic: Int, minor: Boolean): Array<String> = MIXED

    fun name(c: Chord?, spell: Array<String> = MIXED): String {
        if (c == null) return ""
        var s = spell[c.root % 12] + c.sfx
        if (c.bass != null && c.bass != c.root) s += "/" + spell[c.bass % 12]
        return s
    }

    private val ROMAN = arrayOf("I", "♭II", "II", "♭III", "III", "IV", "♯IV", "V", "♭VI", "VI", "♭VII", "VII")
    private val ROMAN_MINOR = arrayOf("I", "♭II", "II", "III", "♯III", "IV", "♯IV", "V", "VI", "♯VI", "VII", "♯VII")

    /** The chord as a number in the key: "vi", "V7", "♭VII". */
    fun roman(c: Chord?, tonic: Int, minor: Boolean): String {
        if (c == null) return ""
        val table = if (minor) ROMAN_MINOR else ROMAN
        var num = table[(c.root - tonic + 12) % 12]
        var rest = c.sfx
        when (family(c.sfx)) {
            'm', 'd' -> {
                num = num.lowercase()
                if (rest.startsWith("m") && !rest.startsWith("maj")) rest = rest.substring(1)
                rest = when (rest) { "dim" -> "°"; "dim7" -> "°7"; "7♭5" -> "ø7"; else -> rest }
            }
            else -> if (c.sfx == "aug") rest = "+"
        }
        var out = num + rest
        if (c.bass != null && c.bass != c.root) out += "/" + table[(c.bass - tonic + 12) % 12]
        return out
    }

    fun keyName(tonic: Int, minor: Boolean, sv: Boolean) =
        keySpell(tonic, minor)[tonic] + if (sv) (if (minor) "-moll" else "-dur") else (if (minor) " minor" else " major")

    // ---------------- key (Plektrum's Hear.keyFromChords) ----------------

    private val MAJ_DIA = setOf(0 to 'M', 2 to 'm', 4 to 'm', 5 to 'M', 7 to 'M', 9 to 'm', 11 to 'd')
    private val MIN_DIA = setOf(0 to 'm', 2 to 'd', 3 to 'M', 5 to 'm', 7 to 'm', 7 to 'M', 8 to 'M', 10 to 'M')

    /** (tonic, minor) best fitting [segs] of (chord, length). Relative keys: the home chord decides. */
    fun keyFromChords(segs: List<Pair<Chord, Double>>): Pair<Int, Boolean> {
        val total = segs.sumOf { it.second }
        var best = 0 to false
        var bestScore = Double.NEGATIVE_INFINITY
        for (t in 0 until 12) for (minor in listOf(false, true)) {
            val dia = if (minor) MIN_DIA else MAJ_DIA
            val home = if (minor) 'm' else 'M'
            var fit = 0.0; var h = 0.0; var tonic = 0.0
            for ((c, len) in segs) {
                val iv = (c.root - t + 12) % 12
                var f = family(c.sfx)
                // power and sus chords have no third: they fit major and minor alike
                if (f == 's') f = if (iv == 0) home else if ((iv to 'M') in dia) 'M' else 'm'
                else if (f == 'a' && (iv to 'M') in dia) f = 'M'
                fit += (if ((iv to f) in dia) 1.0 else -0.6) * len
                if (iv == 0) { tonic += len; if (f == home) h += len }  // time on the tonic: the riff comes home
            }
            var score = if (total > 0) fit / total + 0.6 * h / total + 0.35 * tonic / total else 0.0
            fun isHome(c: Chord) = (c.root - t + 12) % 12 == 0 && family(c.sfx).let { it == home || it == 's' }
            if (segs.isNotEmpty() && isHome(segs.first().first)) score += 0.15
            if (segs.isNotEmpty() && isHome(segs.last().first)) score += 0.2
            if (score > bestScore) { bestScore = score; best = t to minor }
        }
        return best
    }

    /** The key and its changes (a new key holds at least [minLen] seconds), as Stämma finds them. */
    fun findKeys(chords: List<ChordSeg>, minLen: Double = 20.0, penalty: Double = 24.0): List<KeySeg> {
        val segs = chords.filter { it.chord != null && it.end > it.start }
        if (segs.isEmpty()) return emptyList()
        val n = segs.size
        val emit = Array(n) { DoubleArray(12) }
        for ((i, s) in segs.withIndex()) {
            val c = s.chord!!
            var f = family(c.sfx)
            if (f == 's' || f == 'a') f = 'M'
            for (t in 0 until 12) {
                val ok = ((c.root - t + 12) % 12 to f) in MAJ_DIA || ((c.root - t - 9 + 24) % 12 to f) in MIN_DIA
                emit[i][t] = (if (ok) 1.0 else -0.6) * (s.end - s.start)
            }
        }
        var dp = emit[0].copyOf()
        val back = Array(n) { IntArray(12) }
        for (i in 1 until n) {
            var b = 0
            for (t in 1 until 12) if (dp[t] > dp[b]) b = t
            val change = dp[b] - penalty
            val nd = DoubleArray(12)
            for (t in 0 until 12) {
                if (dp[t] >= change) { back[i][t] = t; nd[t] = dp[t] + emit[i][t] }
                else { back[i][t] = b; nd[t] = change + emit[i][t] }
            }
            dp = nd
        }
        val path = IntArray(n)
        path[n - 1] = dp.indices.maxByOrNull { dp[it] }!!
        for (i in n - 1 downTo 1) path[i - 1] = back[i][path[i]]
        val regions = ArrayList<IntArray>()  // [from, to, key]
        for (i in 0 until n) {
            if (regions.isNotEmpty() && regions.last()[2] == path[i]) regions.last()[1] = i
            else regions += intArrayOf(i, i, path[i])
        }
        var changed = true
        while (changed && regions.size > 1) {
            changed = false
            for (j in regions.indices) {
                val r = regions[j]
                if (segs[r[1]].end - segs[r[0]].start < minLen) {
                    val k = if (j > 0) j - 1 else j + 1
                    val merged = intArrayOf(min(r[0], regions[k][0]), max(r[1], regions[k][1]), regions[k][2])
                    regions[min(j, k)] = merged
                    regions.removeAt(max(j, k))
                    changed = true
                    break
                }
            }
        }
        val out = ArrayList<KeySeg>()
        for (r in regions) {
            val part = segs.subList(r[0], r[1] + 1).map { it.chord!! to (it.end - it.start) }
            val (t, minor) = keyFromChords(part)
            if (out.isNotEmpty() && out.last().tonic == t && out.last().minor == minor) continue
            out += KeySeg(if (out.isEmpty()) 0.0 else segs[r[0]].start, t, minor)
        }
        return out
    }
}

/**
 * Finds the chords of a song from its bass and chord instruments: Plektrum's Listen
 * (spectral peaks to a chromagram, chord templates, a chord must win clearly for a moment),
 * the way Stämma does it while listening. Runs on a phone in a few seconds per song.
 */
class ChordFinder(private val rate: Int) {
    private val f1 = max(1, (rate / 22050.0).roundToInt())
    private val sr = rate.toDouble() / f1  // the chord instruments, at about 22 kHz
    private val bsr = sr / 4             // the bass, at an eighth
    private val n = 4096
    private val hop = 2048               // in the chord instruments: about 93 ms
    private val fft = Fft(n)
    private val win = FloatArray(n) { (0.5 - 0.5 * cos(2 * PI * it / n)).toFloat() }

    private class Shape(val sfx: String, val iv: List<Pair<Int, Double>>, val bias: Double)
    private val shapes = listOf(
        Shape("", listOf(0 to 1.0, 4 to 0.9, 7 to 0.8), 0.02),
        Shape("m", listOf(0 to 1.0, 3 to 0.9, 7 to 0.8), 0.015),
        Shape("7", listOf(0 to 1.0, 4 to 0.85, 7 to 0.7, 10 to 0.75), -0.03),
        Shape("maj7", listOf(0 to 1.0, 4 to 0.85, 7 to 0.7, 11 to 0.75), -0.035),
        Shape("m7", listOf(0 to 1.0, 3 to 0.85, 7 to 0.7, 10 to 0.75), -0.03),
        Shape("sus4", listOf(0 to 1.0, 5 to 0.9, 7 to 0.8), -0.04),
        Shape("sus2", listOf(0 to 1.0, 2 to 0.9, 7 to 0.8), -0.045),
        Shape("dim", listOf(0 to 1.0, 3 to 0.9, 6 to 0.85), -0.05),
        Shape("5", listOf(0 to 1.0, 7 to 0.95), -0.06))
    private val tplRoot = IntArray(12 * shapes.size)
    private val tplSfx = Array(12 * shapes.size) { "" }
    private val tplBias = DoubleArray(12 * shapes.size)
    private val tpl = Array(12 * shapes.size) { DoubleArray(12) }

    init {
        var i = 0
        for (r in 0 until 12) for (s in shapes) {
            for ((iv, w) in s.iv) tpl[i][(r + iv) % 12] = w
            val norm = sqrt(tpl[i].sumOf { it * it })
            for (k in 0 until 12) tpl[i][k] /= norm
            tplRoot[i] = r; tplSfx[i] = s.sfx; tplBias[i] = s.bias
            i++
        }
    }

    /**
     * [harmony] and [bass]: mono audio at [rate] (about 22 or 44 kHz; bass may be null).
     * [progress] gets 0..1. Returns the chords with their key.
     */
    fun find(harmony: FloatArray, bass: FloatArray?, progress: (Float) -> Unit = {}): SongChords {
        val h = if (f1 > 1) decimate(harmony, f1, 9000.0 / rate) else harmony
        val b0 = bass ?: harmony
        val b = decimate(if (f1 > 1) decimate(b0, f1, 9000.0 / rate) else b0, 4, 600.0 / sr)
        val frames = if (h.size < n) 0 else (h.size - n) / hop + 1
        val re = FloatArray(n); val im = FloatArray(n)
        val mag = FloatArray(n / 2 + 1)
        val bmag = FloatArray(n / 2 + 1)
        val dt = hop / sr
        val a = 1 - exp(-dt / DECAY)
        val sm = DoubleArray(12)
        val votes = DoubleArray(12)
        val segs = ArrayList<ChordSeg>()
        var cur: IntArray? = null      // [template, bass or -1]
        var curStart = 0.0
        var cand = -1; var candBass = -1; var candT = 0.0
        var silent = 0.0
        fun close(t: Double) {
            val c = cur ?: return
            cur = null
            if (t - curStart < MIN_SEG) return
            val chord = Chord(tplRoot[c[0]], tplSfx[c[0]], c[1].takeIf { it >= 0 })
            val last = segs.lastOrNull()
            val lc = last?.chord
            if (last != null && lc != null && lc.root == chord.root && lc.sfx == chord.sfx && abs(last.end - curStart) < 1.0)
                segs[segs.size - 1] = last.copy(end = t)
            else segs += ChordSeg(curStart, t, chord)
        }
        for (f in 0 until frames) {
            val s0 = f * hop
            // the chord instruments
            for (i in 0 until n) { re[i] = h[s0 + i] * win[i]; im[i] = 0f }
            fft.run(re, im)
            for (k in mag.indices) mag[k] = sqrt(re[k] * re[k] + im[k] * im[k])
            val chroma = peakChroma(mag, sr)
            // the bass: a window of the same length (4 × longer in time), ending where this one ends
            val end = (s0 + n) / 4
            val bs = end - n
            for (i in 0 until n) { val j = bs + i; re[i] = (if (j in b.indices) b[j] else 0f) * win[i]; im[i] = 0f }
            fft.run(re, im)
            for (k in bmag.indices) bmag[k] = sqrt(re[k] * re[k] + im[k] * im[k])
            val bassPc = lowestNote(bmag, bsr)
            var e = 0.0
            for (i in s0 + n - hop until s0 + n) e += h[i] * h[i].toDouble()
            val db = 20 * log10(sqrt(e / hop) + 1e-9)
            val t = (s0 + n / 2) / sr
            if (f % 200 == 0) progress(f.toFloat() / frames)

            for (k in 0 until 12) sm[k] += a * (chroma[k] - sm[k])
            for (k in 0 until 12) votes[k] *= exp(-dt / DECAY)
            if (bassPc >= 0) votes[bassPc] += 1.0
            if (db < -55 || chroma.sum() <= 1e-9) {
                silent += dt
                if (silent > 0.8 && cur != null) close(t)
                continue
            }
            silent = 0.0
            val vsum = votes.sum()
            var bpc = -1
            if (vsum > 0) { val m = votes.indices.maxByOrNull { votes[it] }!!; if (votes[m] >= vsum * 0.45) bpc = m }
            val norm = sqrt(sm.sumOf { it * it })
            if (sm.sum() <= 1e-9 || norm == 0.0) continue
            val sc = DoubleArray(tpl.size)
            var best = 0
            for (i in tpl.indices) {
                var s = tplBias[i]
                for (k in 0 until 12) s += sm[k] / norm * tpl[i][k]
                if (bpc >= 0) s += if (tplRoot[i] == bpc) 0.07 else if (tpl[i][bpc] > 0) 0.015 else -0.07
                sc[i] = s
                if (s > sc[best]) best = i
            }
            val slash = if (bpc >= 0 && bpc != tplRoot[best] && tpl[best][bpc] > 0) bpc else -1
            val c = cur
            if (c != null && c[0] == best) { cand = -1; c[1] = slash; continue }
            val curScore = if (c != null) sc[c[0]] else -1.0
            if (sc[best] < 0.55 || sc[best] - curScore < 0.02) { cand = -1; continue }
            if (cand != best) { cand = best; candBass = slash; candT = t }
            if (t - candT >= HOLD) {
                var start = candT - LAG
                if (c != null) start = max(start, curStart + 1e-3)
                close(start)
                cur = intArrayOf(cand, candBass)
                curStart = start
                cand = -1
            }
        }
        close(h.size / sr)
        progress(1f)
        val chords = segs.map { it.copy(start = max(it.start, 0.0)) }
        return SongChords(chords, Harmony.findKeys(chords), false)
    }

    /** Plektrum's Hear.chroma: clear spectral peaks add to their pitch class. */
    private fun peakChroma(mag: FloatArray, sr: Double, lo: Double = 65.0, hi: Double = 2100.0): DoubleArray {
        val out = DoubleArray(12)
        val bins = mag.size
        val k0 = max(2, (lo * n / sr).toInt())
        val k1 = min(bins - 2, kotlin.math.ceil(hi * n / sr).toInt())
        val pk = ArrayList<DoubleArray>()
        var pmax = 0.0
        for (k in k0..k1) {
            val m = mag[k].toDouble()
            val a = mag[k - 1].toDouble(); val g = mag[k + 1].toDouble()
            if (m <= a || m < g) continue
            val w = max(3, (k * 0.06).roundToInt())
            var loc = 0.0; var cnt = 0
            for (j in max(0, k - w)..min(bins - 1, k + w)) { loc += mag[j]; cnt++ }
            loc /= cnt
            if (m < loc * 1.6) continue
            val den = a - 2 * m + g
            val shift = if (den != 0.0) 0.5 * (a - g) / den else 0.0
            val e = m - loc
            pk += doubleArrayOf((k + shift) * sr / n, e)
            if (e > pmax) pmax = e
        }
        for (p in pk) {
            val f = p[0]; val e = p[1]
            if (e < pmax * 0.04 || e <= 0) continue
            val midi = 69 + 12 * ln(f / 440) / ln(2.0)
            val near = midi.roundToInt()
            val dev = abs(midi - near)
            if (dev > 0.35) continue
            out[((near % 12) + 12) % 12] += sqrt(e) * (1 - dev * 1.5) * (if (f < 260) 1.3 else 1.0)
        }
        return out
    }

    /** Plektrum's Hear.bass: the pitch class of the lowest clear note (-1 if none). */
    private fun lowestNote(mag: FloatArray, sr: Double, lo: Double = 36.0, hi: Double = 150.0, top: Double = 400.0): Int {
        val k0 = max(2, (lo * n / sr).toInt())
        val k1 = kotlin.math.ceil(hi * n / sr).toInt()
        val k2 = min(mag.size - 1, kotlin.math.ceil(top * n / sr).toInt())
        var mx = 0f
        for (k in k0..k2) if (mag[k] > mx) mx = mag[k]
        if (mx <= 0f) return -1
        for (k in k0 + 1..k1) {
            val m = mag[k]
            if (m <= mag[k - 1] || m < mag[k + 1] || m < mx * 0.22f) continue
            val a = mag[k - 1]; val g = mag[k + 1]; val den = a - 2 * m + g
            val f = (k + if (den != 0f) 0.5 * (a - g) / den else 0.0) * sr / n
            val midi = 69 + 12 * ln(f / 440) / ln(2.0)
            if (abs(midi - midi.roundToInt()) > 0.35) continue
            return ((midi.roundToInt() % 12) + 12) % 12
        }
        return -1
    }

    companion object {
        const val HOLD = 0.35
        const val MIN_SEG = 0.6
        const val DECAY = 0.25
        const val LAG = 0.2

        /** Every [factor]th sample, after a windowed-sinc low-pass at [cutoff] (a fraction of the input rate). */
        fun decimate(x: FloatArray, factor: Int, cutoff: Double, taps: Int = 63): FloatArray {
            val half = taps / 2
            val h = FloatArray(taps) { i ->
                val m = i - half
                val sinc = if (m == 0) 2 * cutoff else sin(2 * PI * cutoff * m) / (PI * m)
                (sinc * (0.54 - 0.46 * cos(2 * PI * i / (taps - 1)))).toFloat()
            }
            val out = FloatArray(x.size / factor)
            for (o in out.indices) {
                val c = o * factor
                var s = 0f
                for (i in 0 until taps) {
                    val j = c + i - half
                    if (j >= 0 && j < x.size) s += x[j] * h[i]
                }
                out[o] = s
            }
            return out
        }
    }
}

/** An in-place radix-2 FFT of a fixed size. */
class Fft(private val n: Int) {
    private val cosT = FloatArray(n / 2) { cos(2 * PI * it / n).toFloat() }
    private val sinT = FloatArray(n / 2) { -sin(2 * PI * it / n).toFloat() }
    private val rev = IntArray(n).also { r ->
        val bits = Integer.numberOfTrailingZeros(n)
        for (i in 0 until n) r[i] = Integer.reverse(i) ushr (32 - bits)
    }

    fun run(re: FloatArray, im: FloatArray) {
        for (i in 0 until n) {
            val j = rev[i]
            if (j > i) {
                var t = re[i]; re[i] = re[j]; re[j] = t
                t = im[i]; im[i] = im[j]; im[j] = t
            }
        }
        var size = 2
        while (size <= n) {
            val halfSize = size / 2
            val step = n / size
            var i = 0
            while (i < n) {
                var k = 0
                for (j in i until i + halfSize) {
                    val l = j + halfSize
                    val c = cosT[k]; val s = sinT[k]
                    val tr = re[l] * c - im[l] * s
                    val ti = re[l] * s + im[l] * c
                    re[l] = re[j] - tr; im[l] = im[j] - ti
                    re[j] += tr; im[j] += ti
                    k += step
                }
                i += size
            }
            size *= 2
        }
    }
}

/** A simple guitar shape for a chord (the same as Stämma on the PC): frets low E to high e,
 *  -1 = not played, 0 = open; barre = the fret one finger lies across, or null. */
data class GuitarShape(val frets: List<Int>, val barre: Int?)

object Guitar {
    val TUNING = intArrayOf(4, 9, 2, 7, 11, 4)
    private val KIND = mapOf(
        "" to "", "m" to "m", "7" to "7", "m7" to "m7", "maj7" to "maj7", "sus4" to "sus4", "sus2" to "sus2",
        "7sus4" to "7sus4", "dim" to "dim", "dim7" to "dim7", "m7♭5" to "m7♭5", "aug" to "aug",
        "6" to "6", "m6" to "m6", "5" to "5",
        // richer chords: the plain chord under them, which is what most players strum
        "9" to "7", "11" to "7", "13" to "7", "maj9" to "maj7", "m9" to "m7", "m(maj7)" to "m")
    private val OPEN = mapOf(
        (0 to "") to listOf(-1, 3, 2, 0, 1, 0), (2 to "") to listOf(-1, -1, 0, 2, 3, 2), (4 to "") to listOf(0, 2, 2, 1, 0, 0),
        (7 to "") to listOf(3, 2, 0, 0, 0, 3), (9 to "") to listOf(-1, 0, 2, 2, 2, 0),
        (9 to "m") to listOf(-1, 0, 2, 2, 1, 0), (2 to "m") to listOf(-1, -1, 0, 2, 3, 1), (4 to "m") to listOf(0, 2, 2, 0, 0, 0),
        (0 to "7") to listOf(-1, 3, 2, 3, 1, 0), (2 to "7") to listOf(-1, -1, 0, 2, 1, 2), (4 to "7") to listOf(0, 2, 0, 1, 0, 0),
        (7 to "7") to listOf(3, 2, 0, 0, 0, 1), (9 to "7") to listOf(-1, 0, 2, 0, 2, 0), (11 to "7") to listOf(-1, 2, 1, 2, 0, 2),
        (9 to "m7") to listOf(-1, 0, 2, 0, 1, 0), (2 to "m7") to listOf(-1, -1, 0, 2, 1, 1), (4 to "m7") to listOf(0, 2, 0, 0, 0, 0),
        (0 to "maj7") to listOf(-1, 3, 2, 0, 0, 0), (2 to "maj7") to listOf(-1, -1, 0, 2, 2, 2), (4 to "maj7") to listOf(0, 2, 1, 1, 0, 0),
        (5 to "maj7") to listOf(-1, -1, 3, 2, 1, 0), (7 to "maj7") to listOf(3, 2, 0, 0, 0, 2), (9 to "maj7") to listOf(-1, 0, 2, 1, 2, 0),
        (9 to "sus4") to listOf(-1, 0, 2, 2, 3, 0), (2 to "sus4") to listOf(-1, -1, 0, 2, 3, 3), (4 to "sus4") to listOf(0, 2, 2, 2, 0, 0),
        (9 to "sus2") to listOf(-1, 0, 2, 2, 0, 0), (2 to "sus2") to listOf(-1, -1, 0, 2, 3, 0))
    private val MOVABLE = mapOf(
        "" to listOf(0 to listOf(0, 2, 2, 1, 0, 0), 1 to listOf(-1, 0, 2, 2, 2, 0)),
        "m" to listOf(0 to listOf(0, 2, 2, 0, 0, 0), 1 to listOf(-1, 0, 2, 2, 1, 0)),
        "7" to listOf(0 to listOf(0, 2, 0, 1, 0, 0), 1 to listOf(-1, 0, 2, 0, 2, 0)),
        "m7" to listOf(0 to listOf(0, 2, 0, 0, 0, 0), 1 to listOf(-1, 0, 2, 0, 1, 0)),
        "maj7" to listOf(1 to listOf(-1, 0, 2, 1, 2, 0), 0 to listOf(0, -1, 1, 1, 0, -1)),
        "sus4" to listOf(0 to listOf(0, 2, 2, 2, 0, 0), 1 to listOf(-1, 0, 2, 2, 3, 0)),
        "sus2" to listOf(1 to listOf(-1, 0, 2, 2, 0, 0)),
        "7sus4" to listOf(0 to listOf(0, 2, 0, 2, 0, 0), 1 to listOf(-1, 0, 2, 0, 3, 0)),
        "dim" to listOf(1 to listOf(-1, 0, 1, 2, 1, -1)),
        "dim7" to listOf(1 to listOf(-1, 0, 1, 2, 1, 2)),
        "m7♭5" to listOf(1 to listOf(-1, 0, 1, 0, 1, -1)),
        "aug" to listOf(1 to listOf(-1, 0, 3, 2, 2, 1)),
        "6" to listOf(1 to listOf(-1, 0, 2, 2, 2, 2)),
        "m6" to listOf(1 to listOf(-1, 0, 2, 2, 1, 2)),
        "5" to listOf(0 to listOf(0, 2, 2, -1, -1, -1), 1 to listOf(-1, 0, 2, 2, -1, -1)))

    /** Open chords where there is one, else an E- or A-shape barre as low as it goes. */
    fun shape(c: Chord?): GuitarShape? {
        if (c == null) return null
        val kind = KIND[c.sfx] ?: return null
        val root = ((c.root % 12) + 12) % 12
        OPEN[root to kind]?.let { return GuitarShape(it, null) }
        var best: GuitarShape? = null
        for ((string, rel) in MOVABLE[kind] ?: return null) {
            var fret = ((root - TUNING[string]) % 12 + 12) % 12
            if (fret == 0 && rel.filter { it >= 0 }.min() == 0 && rel.any { it > 3 }) fret = 12
            val frets = rel.map { if (it >= 0) it + fret else -1 }
            val barre = if (fret == 0) null else fret
            if (best == null || (barre ?: 0) < (best.barre ?: 0)) best = GuitarShape(frets, barre)
        }
        return best
    }
}
