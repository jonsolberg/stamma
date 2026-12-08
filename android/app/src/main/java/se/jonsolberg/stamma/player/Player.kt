/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioTrack
import java.io.File
import java.io.RandomAccessFile
import java.nio.ByteOrder
import java.nio.ShortBuffer
import java.nio.channels.FileChannel
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos

/** One part's audio: 16-bit stereo PCM in a file, mapped into memory. */
class Track(val name: String, file: File) {
    val pcm: ShortBuffer
    val frames: Int

    init {
        RandomAccessFile(file, "r").use { raf ->
            val map = raf.channel.map(FileChannel.MapMode.READ_ONLY, 0, raf.length())
            pcm = map.order(ByteOrder.LITTLE_ENDIAN).asShortBuffer()
            frames = (raf.length() / 4).toInt()
        }
    }
}

/**
 * Plays the parts of a song together, each with its own volume, mute and solo, with a loop
 * (A–B) and a slower or faster speed that keeps the pitch.
 */
class Player {
    @Volatile var tracks: List<Track> = emptyList(); private set
    @Volatile var rate = 44100; private set
    @Volatile var playing = false
    /** Playback position in frames of the song. */
    @Volatile var pos = 0.0
    @Volatile var speed = 1f
    @Volatile var loopA = -1
    @Volatile var loopB = -1
    @Volatile var loopOn = false
    @Volatile var volume = FloatArray(0)
    @Volatile var mute = BooleanArray(0)
    @Volatile var solo = BooleanArray(0)
    @Volatile var master = 1f
    /** Called (on the audio thread) when the song plays to its end. */
    var onEnd: (() -> Unit)? = null

    val length: Int get() = tracks.maxOfOrNull { it.frames } ?: 0
    private val lock = Object()
    private var thread: Thread? = null
    @Volatile private var alive = false
    private val stretch = Stretch(::mixAt)

    fun load(newTracks: List<Track>, newRate: Int) {
        synchronized(lock) {
            playing = false
            tracks = newTracks
            if (newRate != rate) { rate = newRate; restart() }
            pos = 0.0
            loopA = -1; loopB = -1; loopOn = false
            volume = FloatArray(newTracks.size) { 0.75f }
            mute = BooleanArray(newTracks.size)
            solo = BooleanArray(newTracks.size)
            gains = FloatArray(newTracks.size)
            stretch.reset(0.0)
        }
        start()
    }

    fun seek(frame: Double) {
        synchronized(lock) {
            pos = frame.coerceIn(0.0, length.toDouble())
            stretch.reset(pos)
        }
    }

    fun start() {
        if (thread != null) return
        alive = true
        thread = Thread(::run, "player").apply { priority = Thread.MAX_PRIORITY; start() }
    }

    fun stop() {
        alive = false
        thread?.join(500)
        thread = null
    }

    private fun restart() {
        if (thread != null) { stop(); start() }
    }

    /** Linear gain for a volume slider value 0..1 (0.75 = as recorded, 1 = +5 dB). */
    private fun gainOf(v: Float): Float { val x = v / 0.75f; return x * x }

    private var gains = FloatArray(0)

    /** Adds the parts at [start] (song frames) into [dst] (stereo, interleaved) for [n] frames. */
    /** Peak level 0..1 of each part in the last block played (for the meters), before its volume. */
    @Volatile var levels = FloatArray(0)

    private fun mixAt(start: Int, dst: FloatArray, n: Int) {
        java.util.Arrays.fill(dst, 0, n * 2, 0f)
        val ts = tracks
        val g = gains
        val lv = FloatArray(ts.size)
        for (t in ts.indices) {
            val gain = g.getOrElse(t) { 0f }
            val tr = ts[t]
            val pcm = tr.pcm
            val f0 = maxOf(0, -start)
            val f1 = minOf(n, tr.frames - start)
            var peak = 0
            if (gain <= 0f) {  // not heard: only its level, from every 8th frame
                var f = f0
                while (f < f1) { val v = abs(pcm.get((start + f) * 2).toInt()); if (v > peak) peak = v; f += 8 }
            } else {
                val k = gain / 32768f
                for (f in f0 until f1) {
                    val i = (start + f) * 2
                    val l = pcm.get(i).toInt(); val r = pcm.get(i + 1).toInt()
                    dst[f * 2] += l * k
                    dst[f * 2 + 1] += r * k
                    val v = maxOf(abs(l), abs(r)); if (v > peak) peak = v
                }
            }
            lv[t] = peak / 32768f
        }
        levels = lv
    }

    private fun targetGains(): FloatArray {
        val n = tracks.size
        val anySolo = solo.any { it }
        return FloatArray(n) { i ->
            val on = if (anySolo) solo.getOrElse(i) { false } else !mute.getOrElse(i) { false }
            if (on) gainOf(volume.getOrElse(i) { 0.75f }) else 0f
        }
    }

    private fun run() {
        val r = rate
        val minBuf = AudioTrack.getMinBufferSize(r, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_FLOAT)
        val at = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(r).setEncoding(AudioFormat.ENCODING_PCM_FLOAT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
            .setBufferSizeInBytes(maxOf(minBuf, BLOCK * 8 * 2))
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        at.play()
        val out = FloatArray(BLOCK * 2)
        val mixed = FloatArray(BLOCK * 2)
        try {
            while (alive) {
                if (!playing) {
                    Thread.sleep(10)
                    continue
                }
                synchronized(lock) {
                    // smooth volume changes over the block
                    val target = targetGains()
                    if (gains.size != target.size) gains = target.copyOf()
                    val before = gains.copyOf()
                    gains = target
                    val sp = speed
                    if (sp == 1f) {
                        val p = pos.toInt()
                        mixAt(p, mixed, BLOCK)
                        if (!before.contentEquals(target)) {
                            // redo with the old gains and crossfade, so a fader move never clicks
                            gains = before
                            mixAt(p, out, BLOCK)
                            gains = target
                            for (f in 0 until BLOCK) {
                                val w = f.toFloat() / BLOCK
                                mixed[f * 2] = out[f * 2] * (1 - w) + mixed[f * 2] * w
                                mixed[f * 2 + 1] = out[f * 2 + 1] * (1 - w) + mixed[f * 2 + 1] * w
                            }
                        }
                        pos = p + BLOCK.toDouble()
                        stretch.reset(pos)
                    } else {
                        pos = stretch.process(mixed, BLOCK, sp.toDouble())
                    }
                    val m = master
                    for (i in 0 until BLOCK * 2) out[i] = (mixed[i] * m).coerceIn(-1f, 1f)
                    // loop and end
                    if (loopOn && loopB > loopA && loopA >= 0 && pos >= loopB) {
                        pos = loopA.toDouble(); stretch.reset(pos)
                    } else if (pos >= length) {
                        playing = false
                        pos = 0.0; stretch.reset(0.0)
                        onEnd?.invoke()
                    }
                }
                at.write(out, 0, BLOCK * 2, AudioTrack.WRITE_BLOCKING)
            }
        } finally {
            at.stop()
            at.release()
        }
    }

    companion object {
        const val BLOCK = 1024
    }
}

/**
 * Plays at another speed with the same pitch (WSOLA): overlapping pieces of the song are
 * taken a little further apart (or closer) than they are played, each one placed where it
 * best continues the sound of the last.
 */
class Stretch(private val source: (Int, FloatArray, Int) -> Unit) {
    private val n = 2048
    private val hop = n / 2
    private val delta = 384
    private val window = FloatArray(n) { (0.5 - 0.5 * cos(2 * PI * it / n)).toFloat() }
    private val acc = FloatArray(n * 2)
    private val cand = FloatArray((n + 2 * delta) * 2)
    private val nat = FloatArray(n * 2)
    private var pending = FloatArray(0)
    private var pendingCount = 0
    private var inPos = 0.0
    private var prev = 0

    fun reset(at: Double) {
        inPos = at
        prev = at.toInt() - hop
        java.util.Arrays.fill(acc, 0f)
        pendingCount = 0
    }

    /** Fills [dst] with [frames] frames at [speed]; returns the song position reached. */
    fun process(dst: FloatArray, frames: Int, speed: Double): Double {
        var filled = 0
        while (filled < frames) {
            if (pendingCount == 0) nextHop(speed)
            val take = minOf(pendingCount, frames - filled)
            val from = hop - pendingCount
            System.arraycopy(pending, from * 2, dst, filled * 2, take * 2)
            pendingCount -= take
            filled += take
        }
        return inPos
    }

    private fun nextHop(speed: Double) {
        val nominal = inPos.toInt()
        val natural = prev + hop
        source(natural, nat, n / 2)
        source(nominal - delta, cand, n + 2 * delta)
        // the offset whose start sounds most like the natural continuation (mono, every 2nd sample)
        var best = delta
        var bestScore = Double.NEGATIVE_INFINITY
        var o = 0
        while (o <= 2 * delta) {
            var s = 0.0
            var i = 0
            while (i < n / 2) {
                val a = cand[(o + i) * 2] + cand[(o + i) * 2 + 1]
                val b = nat[i * 2] + nat[i * 2 + 1]
                s += a * b
                i += 2
            }
            if (s > bestScore) { bestScore = s; best = o }
            o += 2
        }
        val start = nominal - delta + best
        for (i in 0 until n) {
            val w = window[i]
            acc[i * 2] += cand[(best + i) * 2] * w
            acc[i * 2 + 1] += cand[(best + i) * 2 + 1] * w
        }
        if (pending.size != hop * 2) pending = FloatArray(hop * 2)
        System.arraycopy(acc, 0, pending, 0, hop * 2)
        System.arraycopy(acc, hop * 2, acc, 0, (n - hop) * 2)
        java.util.Arrays.fill(acc, (n - hop) * 2, n * 2, 0f)
        pendingCount = hop
        prev = start
        inPos += hop * speed
    }
}
