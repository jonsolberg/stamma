/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.view.GestureDetector
import android.view.MotionEvent
import android.view.View

/**
 * The chord heard now and the next one, the key, and the chords along time with the
 * moment heard now a quarter of the way in. Tap a chord to play from it; long-press a chord
 * to repeat it (long-press another to repeat from one to the other). Tap the key to show
 * the chords as numbers in it.
 */
class ChordView(ctx: Context, private val colors: Colors) : View(ctx) {
    class Colors(val text: Int, val muted: Int, val accent: Int, val card: Int, val line: Int)

    var chords: SongChords? = null; set(v) { field = v; invalidate() }
    /** Shown instead of the chords while they are being found. */
    var message: String = ""; set(v) { field = v; invalidate() }
    var numbers = false; set(v) { field = v; invalidate() }
    var swedish = false
    /** Seconds heard now. */
    var now = 0.0
    var onSeek: ((Double) -> Unit)? = null
    var onLoop: ((ChordSeg) -> Unit)? = null
    var onNumbers: ((Boolean) -> Unit)? = null

    private val d = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val box = RectF()
    private val before = 2.0
    private val after = 6.0
    /** Guitar, piano or both: what shows under the chord's name. */
    var instrument = "guitar"
        set(v) { field = v; invalidate() }
    private var pianoChord: Chord? = null
    private var pianoNotes: List<Int>? = null
    private val laneLeft get() = when (instrument) { "piano" -> 168 * d; "both" -> 172 * d; else -> 122 * d }

    fun tick(seconds: Double) {
        if (seconds != now) { now = seconds; invalidate() }
    }

    private fun spell(): Pair<Array<String>, KeySeg?> {
        val k = chords?.keyAt(now)
        return (if (k != null) Harmony.keySpell(k.tonic, k.minor) else Harmony.MIXED) to k
    }

    private fun text(c: Chord?): String {
        val (sp, k) = spell()
        return if (numbers && k != null) Harmony.roman(c, k.tonic, k.minor) else Harmony.name(c, sp)
    }

    private fun timeAt(x: Float): Double {
        val w = width - laneLeft
        return now + ((x - laneLeft) / w) * (before + after) - before
    }

    private fun xAt(t: Double): Float {
        val w = width - laneLeft
        return laneLeft + ((t - now + before) / (before + after) * w).toFloat()
    }

    private fun segAt(x: Float): ChordSeg? {
        if (x < laneLeft) return null
        val t = timeAt(x)
        return chords?.chords?.firstOrNull { it.chord != null && it.start <= t && t < it.end }
    }

    private val gestures = GestureDetector(ctx, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true
        override fun onSingleTapUp(e: MotionEvent): Boolean {
            if (e.x < laneLeft) {  // the chord now / the key: numbers on or off
                if (chords?.keys?.isNotEmpty() == true) { numbers = !numbers; onNumbers?.invoke(numbers) }
                return true
            }
            val s = segAt(e.x)
            onSeek?.invoke(s?.start ?: timeAt(e.x))
            return true
        }
        override fun onLongPress(e: MotionEvent) {
            segAt(e.x)?.let { onLoop?.invoke(it); performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS) }
        }
    })

    override fun onTouchEvent(e: MotionEvent) = gestures.onTouchEvent(e) || super.onTouchEvent(e)

    /** A small chord box: strings, frets, × for strings not played, o for open, the barre. */
    private fun drawShape(c: Canvas, s: GuitarShape, left: Float, top: Float) {
        val played = s.frets.filter { it > 0 }
        val base = s.barre ?: if (played.isEmpty() || played.max() <= 4) 1 else played.min()
        val dx = 7.6f * d; val dy = 9f * d; val rows = 4
        val x0 = left + 4 * d; val y0 = top + 10 * d
        val xs = (0 until 6).map { x0 + it * dx }
        val y1 = y0 + rows * dy
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = d
        paint.color = (colors.muted and 0x00FFFFFF) or 0x70000000
        for (x in xs) c.drawLine(x, y0, x, y1, paint)
        for (r in 0..rows) c.drawLine(xs[0], y0 + r * dy, xs[5], y0 + r * dy, paint)
        paint.style = Paint.Style.FILL
        paint.textAlign = Paint.Align.CENTER
        paint.typeface = Typeface.DEFAULT_BOLD
        paint.textSize = 8 * d
        if (base == 1) {
            paint.color = colors.muted
            c.drawRect(xs[0], y0 - 2.5f * d, xs[5], y0, paint)
        } else {
            paint.color = colors.muted
            paint.textAlign = Paint.Align.LEFT
            c.drawText("${base}fr", xs[5] + 3 * d, y0 + dy * 0.75f, paint)
            paint.textAlign = Paint.Align.CENTER
        }
        for ((i, f) in s.frets.withIndex()) if (f <= 0) {
            paint.color = colors.muted
            c.drawText(if (f < 0) "×" else "o", xs[i], y0 - 4 * d, paint)
        }
        paint.color = colors.accent
        s.barre?.let { b ->
            val on = s.frets.indices.filter { s.frets[it] == b }
            if (on.size > 1) {
                val y = y0 + (b - base + 0.5f) * dy
                box.set(xs[on.first()] - 3 * d, y - 3 * d, xs[on.last()] + 3 * d, y + 3 * d)
                c.drawRoundRect(box, 3 * d, 3 * d, paint)
            }
        }
        for ((i, f) in s.frets.withIndex())
            if (f > 0 && f != s.barre) c.drawCircle(xs[i], y0 + (f - base + 0.5f) * dy, 3 * d, paint)
    }

    override fun onDraw(c: Canvas) {
        val h = height.toFloat()
        val sc = chords
        // left: the chord now, the next one and the key
        val (cur, next) = sc?.at(now) ?: (null to null)
        paint.typeface = Typeface.DEFAULT_BOLD
        paint.textAlign = Paint.Align.LEFT
        paint.color = colors.accent
        paint.textSize = 30 * d
        val big = if (sc == null) "" else text(cur?.chord).ifEmpty { "–" }
        var size = 30 * d
        while (size > 14 * d && paint.measureText(big) > laneLeft - 10 * d) { size -= d; paint.textSize = size }
        val base = 30 * d
        c.drawText(big, 0f, base, paint)
        // under it: the guitar shape, with the next chord and the key beside it
        val shape = if (instrument != "piano") Guitar.shape(cur?.chord) else null
        var textX = if (shape != null) { drawShape(c, shape, 0f, base + 8 * d); 56 * d } else 0f
        if (instrument != "guitar" && cur?.chord != null) {
            if (cur.chord != pianoChord) { pianoNotes = Piano.voicing(cur.chord, pianoNotes); pianoChord = cur.chord }
            Piano.draw(c, paint, textX, base + 10 * d, 108 * d, 42 * d, pianoNotes, colors.accent, d)
            textX += 116 * d
        }
        if (instrument == "both") textX = laneLeft  // no room for the text beside both shapes
        paint.style = Paint.Style.FILL
        paint.typeface = Typeface.DEFAULT
        paint.textAlign = Paint.Align.LEFT
        paint.textSize = 12 * d
        paint.color = colors.muted
        val (_, key) = spell()
        val nextText = if (next != null) (if (swedish) "Sedan " else "Next ") + text(next.chord) else ""
        c.drawText(nextText, textX, base + 24 * d, paint)
        if (key != null) {
            paint.typeface = Typeface.DEFAULT_BOLD
            paint.textSize = 10 * d
            var k = Harmony.keyName(key.tonic, key.minor, swedish).uppercase()
            while (k.isNotEmpty() && paint.measureText(k) > laneLeft - textX - 6 * d) k = k.dropLast(1)
            c.drawText(k, textX, base + 39 * d, paint)
        }
        // right: the lane
        val top = 4 * d; val bottom = h - 4 * d
        box.set(laneLeft, top, width.toFloat(), bottom)
        paint.style = Paint.Style.FILL
        paint.color = colors.card
        c.drawRoundRect(box, 10 * d, 10 * d, paint)
        if (sc == null) {
            paint.color = colors.muted
            paint.textSize = 13 * d
            paint.typeface = Typeface.DEFAULT
            paint.textAlign = Paint.Align.CENTER
            c.drawText(message, (laneLeft + width) / 2, h / 2 + 5 * d, paint)
            return
        }
        c.save()
        c.clipRect(box)
        val lo = now - before; val hi = now + after
        paint.textSize = 15 * d
        paint.typeface = Typeface.DEFAULT_BOLD
        paint.textAlign = Paint.Align.LEFT
        for (s in sc.chords) {
            if (s.chord == null || s.end < lo || s.start > hi) continue
            val x0 = xAt(s.start) + 1.5f * d; val x1 = xAt(s.end) - 1.5f * d
            if (x1 - x0 < 3 * d) continue
            val here = s.start <= now && now < s.end
            box.set(x0, top + 6 * d, x1, bottom - 6 * d)
            paint.style = Paint.Style.FILL
            paint.color = if (here) (colors.accent and 0x00FFFFFF) or 0x30000000 else colors.line
            c.drawRoundRect(box, 7 * d, 7 * d, paint)
            if (here) {
                paint.style = Paint.Style.STROKE; paint.strokeWidth = d; paint.color = colors.accent
                c.drawRoundRect(box, 7 * d, 7 * d, paint)
                paint.style = Paint.Style.FILL
            }
            paint.color = if (here) colors.accent else colors.text
            var t = text(s.chord)
            val room = box.width() - 12 * d
            while (t.isNotEmpty() && paint.measureText(t) > room) t = t.dropLast(1)
            // the name stays clear of the line that marks now
            val nowX = xAt(now)
            var tx = x0 + 6 * d
            if (here && nowX + 4 * d > tx && nowX < x1 - paint.measureText(t) - 6 * d) tx = nowX + 6 * d
            c.drawText(t, tx, (top + bottom) / 2 + 5 * d, paint)
        }
        // key changes
        paint.textSize = 9 * d
        paint.color = colors.muted
        for (k in sc.keys) if (k.start > 0 && k.start in lo..hi)
            c.drawText(Harmony.keyName(k.tonic, k.minor, swedish), xAt(k.start) + 3 * d, bottom - 0.5f * d, paint)
        // now
        paint.color = colors.accent
        paint.strokeWidth = 2 * d
        val x = xAt(now)
        c.drawLine(x, top + 2 * d, x, bottom - 2 * d, paint)
        c.restore()
    }
}
