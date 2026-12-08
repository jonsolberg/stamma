/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.content.Context
import android.media.AudioFormat
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.net.Uri
import java.io.EOFException
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Decodes any audio file Android can read (mp3, m4a, ogg, flac, wav …) to float PCM. */
object AudioDecoder {
    /**
     * Calls [sink] with interleaved float samples (buffer, frames, channels, sampleRate).
     * [progress] gets 0..1 when the duration is known.
     */
    fun decode(ctx: Context, uri: Uri, progress: (Float) -> Unit, sink: (FloatArray, Int, Int, Int) -> Unit) {
        val ex = MediaExtractor()
        try {
            ex.setDataSource(ctx, uri, null)
            var track = -1
            for (i in 0 until ex.trackCount) {
                if (ex.getTrackFormat(i).getString(MediaFormat.KEY_MIME)?.startsWith("audio/") == true) { track = i; break }
            }
            if (track < 0) throw IOException("No audio in file")
            ex.selectTrack(track)
            val fmt = ex.getTrackFormat(track)
            val mime = fmt.getString(MediaFormat.KEY_MIME)!!
            val durUs = if (fmt.containsKey(MediaFormat.KEY_DURATION)) fmt.getLong(MediaFormat.KEY_DURATION) else 0L
            var sr = fmt.getInteger(MediaFormat.KEY_SAMPLE_RATE)
            var ch = fmt.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
            var enc = AudioFormat.ENCODING_PCM_16BIT
            val codec = MediaCodec.createDecoderByType(mime)
            codec.configure(fmt, null, null, 0)
            codec.start()
            val info = MediaCodec.BufferInfo()
            var inEos = false
            var outEos = false
            var floats = FloatArray(0)
            var idleLoops = 0
            try {
                while (!outEos) {
                    if (!inEos) {
                        val i = codec.dequeueInputBuffer(10_000)
                        if (i >= 0) {
                            val b = codec.getInputBuffer(i)!!
                            val n = ex.readSampleData(b, 0)
                            if (n < 0) {
                                codec.queueInputBuffer(i, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
                                inEos = true
                            } else {
                                codec.queueInputBuffer(i, 0, n, ex.sampleTime, 0)
                                if (durUs > 0) progress((ex.sampleTime.toFloat() / durUs).coerceIn(0f, 1f))
                                ex.advance()
                            }
                        }
                    }
                    val o = codec.dequeueOutputBuffer(info, 10_000)
                    when {
                        o == MediaCodec.INFO_OUTPUT_FORMAT_CHANGED -> {
                            val f = codec.outputFormat
                            sr = f.getInteger(MediaFormat.KEY_SAMPLE_RATE)
                            ch = f.getInteger(MediaFormat.KEY_CHANNEL_COUNT)
                            if (f.containsKey(MediaFormat.KEY_PCM_ENCODING)) enc = f.getInteger(MediaFormat.KEY_PCM_ENCODING)
                        }
                        o >= 0 -> {
                            idleLoops = 0
                            val b = codec.getOutputBuffer(o)!!
                            b.position(info.offset)
                            b.limit(info.offset + info.size)
                            b.order(ByteOrder.nativeOrder())
                            val samples = when (enc) {
                                AudioFormat.ENCODING_PCM_FLOAT -> info.size / 4
                                AudioFormat.ENCODING_PCM_8BIT -> info.size
                                else -> info.size / 2
                            }
                            if (floats.size < samples) floats = FloatArray(samples)
                            when (enc) {
                                AudioFormat.ENCODING_PCM_FLOAT -> b.asFloatBuffer().get(floats, 0, samples)
                                AudioFormat.ENCODING_PCM_8BIT -> for (k in 0 until samples) floats[k] = ((b.get().toInt() and 0xff) - 128) / 128f
                                else -> { val sb = b.asShortBuffer(); for (k in 0 until samples) floats[k] = sb.get() / 32768f }
                            }
                            if (ch > 0 && samples >= ch) sink(floats, samples / ch, ch, sr)
                            codec.releaseOutputBuffer(o, false)
                            if ((info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) outEos = true
                        }
                        else -> if (inEos && ++idleLoops > 300) outEos = true // give up after ~3 s of silence
                    }
                }
            } finally {
                try { codec.stop() } catch (_: Exception) { }
                codec.release()
            }
        } finally {
            ex.release()
        }
    }
}

/** AAC-LC in an .m4a container, fed with float PCM. */

/** Streaming WAV reader for 8/16/24/32-bit integer PCM and 32/64-bit float. */
class WavReader(private val input: InputStream) {
    var sampleRate = 0; private set
    var channels = 0; private set
    private var bits = 0
    private var isFloat = false
    private var remaining = 0L
    private val hdr = ByteArray(8)

    init {
        readFully(hdr, 4)
        val riff = String(hdr, 0, 4, Charsets.US_ASCII)
        if (riff != "RIFF" && riff != "RF64") throw IOException("Not a WAV file")
        skip(4)
        readFully(hdr, 4)
        if (String(hdr, 0, 4, Charsets.US_ASCII) != "WAVE") throw IOException("Not a WAV file")
        var gotFmt = false
        while (true) {
            readFully(hdr, 8)
            val id = String(hdr, 0, 4, Charsets.US_ASCII)
            var size = le32(hdr, 4).toLong() and 0xffffffffL
            if (id == "fmt ") {
                val f = ByteArray(size.toInt())
                readFully(f, f.size)
                var fmt = le16(f, 0)
                channels = le16(f, 2)
                sampleRate = le32(f, 4)
                bits = le16(f, 14)
                if (fmt == 0xFFFE && f.size >= 26) fmt = le16(f, 24) // WAVE_FORMAT_EXTENSIBLE sub-format
                isFloat = fmt == 3
                if (fmt != 1 && fmt != 3) throw IOException("Unsupported WAV encoding ($fmt)")
                gotFmt = true
                if (size % 2 == 1L) skip(1)
            } else if (id == "data") {
                if (!gotFmt) throw IOException("Broken WAV file")
                if (size == 0xffffffffL || size == 0L) size = Long.MAX_VALUE // streaming / RF64
                remaining = size
                break
            } else {
                skip(size + (size and 1))
            }
        }
        if (channels <= 0 || sampleRate <= 0 || bits !in intArrayOf(8, 16, 24, 32, 64)) throw IOException("Unsupported WAV format")
    }

    private val bytesPerSample get() = bits / 8
    private var buf = ByteArray(0)

    /** Reads up to maxFrames frames, interleaved, into dst. Returns frames read, or 0 at the end. */
    fun read(dst: FloatArray, maxFrames: Int): Int {
        val frameBytes = bytesPerSample * channels
        var want = minOf(maxFrames.toLong() * frameBytes, remaining).toInt()
        want -= want % frameBytes
        if (want <= 0) return 0
        if (buf.size < want) buf = ByteArray(want)
        var got = 0
        while (got < want) {
            val r = input.read(buf, got, want - got)
            if (r < 0) break
            got += r
        }
        got -= got % frameBytes
        remaining -= got
        val samples = got / bytesPerSample
        var p = 0
        for (i in 0 until samples) {
            dst[i] = when {
                isFloat && bits == 32 -> java.lang.Float.intBitsToFloat(le32(buf, p))
                isFloat && bits == 64 -> java.lang.Double.longBitsToDouble(le64(buf, p)).toFloat()
                bits == 8 -> ((buf[p].toInt() and 0xff) - 128) / 128f
                bits == 16 -> le16s(buf, p) / 32768f
                bits == 24 -> ((buf[p].toInt() and 0xff) or ((buf[p + 1].toInt() and 0xff) shl 8) or (buf[p + 2].toInt() shl 16)) / 8388608f
                else -> le32(buf, p) / 2147483648f
            }
            p += bytesPerSample
        }
        return samples / channels
    }

    private fun readFully(b: ByteArray, n: Int) {
        var got = 0
        while (got < n) {
            val r = input.read(b, got, n - got)
            if (r < 0) throw EOFException()
            got += r
        }
    }

    private fun skip(n: Long) {
        var left = n
        val tmp = ByteArray(4096)
        while (left > 0) {
            val r = input.read(tmp, 0, minOf(left, tmp.size.toLong()).toInt())
            if (r < 0) throw EOFException()
            left -= r
        }
    }

    companion object {
        fun le16(b: ByteArray, o: Int) = (b[o].toInt() and 0xff) or ((b[o + 1].toInt() and 0xff) shl 8)
        fun le16s(b: ByteArray, o: Int) = (b[o].toInt() and 0xff) or (b[o + 1].toInt() shl 8)
        fun le32(b: ByteArray, o: Int) = (b[o].toInt() and 0xff) or ((b[o + 1].toInt() and 0xff) shl 8) or
            ((b[o + 2].toInt() and 0xff) shl 16) or (b[o + 3].toInt() shl 24)
        fun le64(b: ByteArray, o: Int) = (le32(b, o).toLong() and 0xffffffffL) or (le32(b, o + 4).toLong() shl 32)
    }
}

/**
 * Decodes an audio file to 16-bit stereo PCM in [out] (interleaved, little-endian), resampled
 * to [rate] when it is not 0 (else at the file's own rate). Returns (frames, rate).
 */
fun decodeToPcm(ctx: Context, uri: Uri, fileName: String, out: File, rate: Int, progress: (Float) -> Unit): Pair<Int, Int> {
    var frames = 0
    var outRate = rate
    val bb = ByteBuffer.allocate(8192 * 4).order(ByteOrder.LITTLE_ENDIAN)
    out.outputStream().buffered(1 shl 16).use { os ->
        // linear resampler state (stereo)
        var step = 1.0
        var next = 0.0
        var k = 0L
        var pl = 0f
        var pr = 0f
        var srcRate = 0
        fun put(l: Float, r: Float) {
            if (bb.remaining() < 4) { os.write(bb.array(), 0, bb.position()); bb.clear() }
            bb.putShort((l.coerceIn(-1f, 1f) * 32767f).toInt().toShort())
            bb.putShort((r.coerceIn(-1f, 1f) * 32767f).toInt().toShort())
            frames++
        }
        val sink: (FloatArray, Int, Int, Int) -> Unit = { buf, n, ch, sr ->
            if (sr != srcRate) {
                srcRate = sr
                if (outRate == 0) outRate = sr
                step = sr.toDouble() / outRate
            }
            for (f in 0 until n) {
                val l = buf[f * ch]
                val r = if (ch > 1) buf[f * ch + 1] else l
                if (step == 1.0) put(l, r) else {
                    // emit every output sample that falls between the previous input sample and this one
                    while (next <= k) {
                        val frac = (next - (k - 1)).toFloat().coerceIn(0f, 1f)
                        if (k == 0L) put(l, r) else put(pl + (l - pl) * frac, pr + (r - pr) * frac)
                        next += step
                    }
                    pl = l; pr = r; k++
                }
            }
        }
        var handled = false
        if (fileName.lowercase().endsWith(".wav")) {
            ctx.contentResolver.openInputStream(uri)!!.buffered(1 shl 16).use { input ->
                val rd = try { WavReader(input) } catch (_: IOException) { null }
                if (rd != null) {
                    val buf = FloatArray(8192 * rd.channels)
                    while (true) {
                        val n = rd.read(buf, 8192)
                        if (n <= 0) break
                        sink(buf, n, rd.channels, rd.sampleRate)
                    }
                    handled = true
                }
            }
        }
        if (!handled) AudioDecoder.decode(ctx, uri, progress, sink)
        os.write(bb.array(), 0, bb.position())
    }
    return Pair(frames, outRate)
}
