/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.app.Dialog
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.os.SystemClock
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import kotlin.math.min

private val POS_COLORS = intArrayOf(
    Color.parseColor("#5AA9F0"), Color.parseColor("#C792EA"), Color.parseColor("#4ECDC4"),
    Color.parseColor("#F07178"), Color.parseColor("#E5D35B"), Color.parseColor("#A3D977"), Color.parseColor("#B3B9FF"))
private val BLUE_NOTE = Color.parseColor("#7DB4F5")

/**
 * The chord sheet, as in Stämma on the PC: a scale to solo with in the song's key, shown on
 * the neck with its fingering positions, and the song's chords bar by bar following the music.
 */
class ChordSheet(private val a: MainActivity, private val sv: Boolean, private val onSeek: (Double) -> Unit) {
    private fun tr(en: String, svText: String) = if (sv) svText else en

    private var chords: SongChords? = null
    private var beats: SongBeats? = null
    private var dialog: Dialog? = null
    val showing get() = dialog?.isShowing == true

    // state
    private var keyShown: KeySeg? = null
    private var scales: List<Scale> = emptyList()
    private var choice = 0
    private var followLast: Triple<String, Int, List<Int>>? = null
    private var effShown: Triple<String, Int, List<Int>>? = null
    private var curChord: Chord? = null
    private var userScrolled = 0L
    private var scaleDirty = true

    // views
    private lateinit var keyLbl: TextView
    private lateinit var scaleRow: FlowRow
    private lateinit var scaleTitle: TextView
    private lateinit var why: TextView
    private lateinit var neck: NeckView
    private lateinit var neckScroll: HorizontalScrollView
    private lateinit var posRow: FlowRow
    private lateinit var numberingBtn: TextView
    private lateinit var barsView: BarsView
    private lateinit var barsScroll: ScrollView
    private lateinit var shapesRow: LinearLayout
    private lateinit var shapesScroll: HorizontalScrollView
    private lateinit var caption: TextView
    private lateinit var instrBtn: TextView
    private var shapeChords: List<Chord> = emptyList()

    /** Guitar, piano or both: which chord shapes show, here and under the chord on the main screen. */
    var instrument = a.prefs.getString("chord_instrument", "guitar") ?: "guitar"
        private set

    private fun instrumentName() = when (instrument) {
        "piano" -> tr("Piano", "Piano"); "both" -> tr("Guitar + piano", "Gitarr + piano"); else -> tr("Guitar", "Gitarr")
    }

    private fun nextInstrument() {
        instrument = when (instrument) { "guitar" -> "piano"; "piano" -> "both"; else -> "guitar" }
        a.prefs.edit().putString("chord_instrument", instrument).apply()
        instrBtn.text = instrumentName()
        a.instrumentChanged(instrument)
        shapeCardsFor(shapeChords)
        curChord = null
    }

    /** The song's chords as guitar shapes and/or piano voicings, in the order they first come. */
    private fun shapeCardsFor(chords: List<Chord>) {
        shapeChords = chords
        shapesRow.removeAllViews()
        shapeCards.clear()
        val (w, h) = when (instrument) { "piano" -> 124 to 86; "both" -> 124 to 150; else -> 84 to 104 }
        for (ch in chords) {
            val card = ShapeCard(a, name(ch), if (instrument != "piano") Guitar.shape(ch) else null,
                if (instrument != "guitar") Piano.voicing(ch) else null)
            shapesRow.addView(card, LinearLayout.LayoutParams(a.dp(w), a.dp(h)).apply { rightMargin = a.dp(6) })
            shapeCards += ch to card
        }
    }
    private lateinit var tabScales: android.widget.ImageView
    private lateinit var tabChords: android.widget.ImageView
    private lateinit var pageScales: View
    private lateinit var pageChords: View
    private var playBtn: android.widget.ImageView? = null
    private var timeLbl: TextView? = null
    private var scalesShown = false
    private val shapeCards = ArrayList<Pair<Chord, ShapeCard>>()

    fun setSong(c: SongChords?, b: SongBeats?) {
        chords = c
        beats = b
        keyShown = null; scales = emptyList(); followLast = null; effShown = null; curChord = null
        if (showing) build()
    }

    fun open() {
        if (showing) return
        val d = Dialog(a, android.R.style.Theme_DeviceDefault_NoActionBar)
        val root = LinearLayout(a).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(a.BG) }
        root.setPadding(a.dp(14), a.dp(12), a.dp(14), a.dp(10))
        // header: title, key, close
        // one row: title, key, the two pages as icons, close
        val head = LinearLayout(a).apply { gravity = Gravity.CENTER_VERTICAL }
        head.addView(a.label(tr("Chord sheet", "Ackordblad"), 19f, a.TEXT, true).apply {
            maxLines = 1; ellipsize = android.text.TextUtils.TruncateAt.END
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        keyLbl = a.label("", 12f, a.MUTED, true)
        head.addView(keyLbl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { leftMargin = a.dp(8) })
        fun tab(res: Int, desc: String, scalesPage: Boolean) = android.widget.ImageView(a).apply {
            setImageResource(res)
            scaleType = android.widget.ImageView.ScaleType.CENTER
            contentDescription = desc
            setOnClickListener { showPage(scalesPage) }
            a.pressable(this)
        }
        tabChords = tab(R.drawable.ic_chords, tr("Chords", "Ackord"), false)
        tabScales = tab(R.drawable.ic_scales, tr("Scales", "Skalor"), true)
        head.addView(tabChords, LinearLayout.LayoutParams(a.dp(44), a.dp(40)).apply { leftMargin = a.dp(10) })
        head.addView(tabScales, LinearLayout.LayoutParams(a.dp(44), a.dp(40)).apply { leftMargin = a.dp(6) })
        head.addView(a.button("✕", 15f) { d.dismiss() }, LinearLayout.LayoutParams(a.dp(40), a.dp(40)).apply { leftMargin = a.dp(10) })
        root.addView(head)
        val pages = FrameLayout(a)
        pageScales = scalesPage()
        pageChords = chordsPage()
        pages.addView(pageScales)
        pages.addView(pageChords)
        root.addView(pages, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = a.dp(10) })
        root.addView(transport(), LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(8) })
        d.setContentView(root)
        d.window?.apply {
            setLayout(WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT)
            statusBarColor = a.BG
            navigationBarColor = a.BG
        }
        root.setOnApplyWindowInsetsListener { v, insets ->
            val bars = insets.getInsets(android.view.WindowInsets.Type.systemBars() or android.view.WindowInsets.Type.displayCutout())
            v.setPadding(a.dp(14) + bars.left, a.dp(12) + bars.top, a.dp(14) + bars.right, a.dp(10) + bars.bottom)
            insets
        }
        dialog = d
        showPage(a.prefs.getBoolean("sheet_scales", false))
        build()
        d.show()
    }

    /** Play/pause and ±5 s, so the music can be started and stopped without leaving the sheet. */
    private fun transport(): View {
        val row = LinearLayout(a).apply { gravity = Gravity.CENTER_VERTICAL }
        timeLbl = a.label("", 13f, a.MUTED, true)
        row.addView(timeLbl, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        fun add(v: View, w: Int, h: Int) = row.addView(v, LinearLayout.LayoutParams(a.dp(w), a.dp(h)).apply { leftMargin = a.dp(8) })
        add(a.button("−5", 14f) { a.player.seek(a.player.pos - 5 * a.player.rate) }.apply { background = a.round(a.CARD_HI, 22) }, 52, 44)
        playBtn = android.widget.ImageView(a).apply {
            scaleType = android.widget.ImageView.ScaleType.FIT_CENTER
            setPadding(a.dp(13), a.dp(13), a.dp(13), a.dp(13))
            background = a.round(a.ACCENT, 28)
            setOnClickListener { a.togglePlay() }
        }
        add(playBtn!!, 54, 54)
        add(a.button("+5", 14f) { a.player.seek(a.player.pos + 5 * a.player.rate) }.apply { background = a.round(a.CARD_HI, 22) }, 52, 44)
        row.addView(View(a), LinearLayout.LayoutParams(0, 1, 1f))
        refreshPlay(a.player.playing)
        return row
    }

    fun refreshPlay(playing: Boolean) {
        playBtn?.setImageDrawable(a.tinted(if (playing) R.drawable.ic_pause else R.drawable.ic_play, Color.parseColor("#1A1D23")))
    }

    private fun showPage(scalesPage: Boolean) {
        scalesShown = scalesPage
        pageScales.visibility = if (scalesPage) View.VISIBLE else View.GONE
        pageChords.visibility = if (scalesPage) View.GONE else View.VISIBLE
        for ((v, on) in listOf(tabScales to scalesPage, tabChords to !scalesPage)) {
            v.background = a.round(if (on) a.ACCENT else a.CARD_HI, 12)
            v.drawable.mutate().setTint(if (on) a.BG else a.TEXT)
        }
        a.prefs.edit().putBoolean("sheet_scales", scalesPage).apply()
        if (scalesPage) scaleDirty = true else follow(force = true)
    }

    private fun card() = LinearLayout(a).apply {
        orientation = LinearLayout.VERTICAL
        background = a.round(a.CARD, 16, if (a.dark) 0 else a.LINE)
        setPadding(a.dp(12), a.dp(10), a.dp(12), a.dp(12))
    }

    private fun caps(text: String) = a.label(text, 11f, a.MUTED, true).apply { letterSpacing = 0.08f }

    private fun scalesPage(): View {
        val scroll = ScrollView(a)
        val col = card()
        col.addView(caps(tr("SOLO WITH", "SOLA MED")))
        scaleRow = FlowRow(a, a.dp(6))
        col.addView(scaleRow,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(6) })
        scaleTitle = a.label("", 18f, a.TEXT, true)
        col.addView(scaleTitle, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(12) })
        why = a.label("", 14f, a.TEXT)
        col.addView(why, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(4) })
        // the neck: wider than the phone, so it scrolls sideways (turn the phone for more of it)
        neck = NeckView(a)
        neck.onPosition = { k -> togglePosition(k) }
        neckScroll = HorizontalScrollView(a).apply { isHorizontalScrollBarEnabled = false; addView(neck) }
        col.addView(neckScroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, a.dp(230)).apply { topMargin = a.dp(12) })
        // the positions
        val prow = LinearLayout(a).apply { gravity = Gravity.CENTER_VERTICAL }
        prow.addView(caps(tr("POSITIONS", "LÄGEN")), LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        numberingBtn = a.button("", 12f) { nextNumbering() }
        prow.addView(numberingBtn, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, a.dp(34)))
        col.addView(prow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(10) })
        posRow = FlowRow(a, a.dp(6))
        col.addView(posRow,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(6) })
        col.addView(a.label(tr("Orange: the root  ·  blue: the blue note  ·  white ring: a note of the chord heard now  ·  " +
            "small circle: a chord note outside the scale. Tap a position to show its notes in colour.",
            "Orange: grundtonen  ·  blå: blå tonen  ·  vit ring: en ton i ackordet som hörs nu  ·  " +
            "liten ring: en ackordton utanför skalan. Tryck på ett läge för att färga dess toner."), 12f, a.MUTED),
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(10) })
        scroll.addView(col)
        return scroll
    }

    private fun chordsPage(): View {
        val col = LinearLayout(a).apply { orientation = LinearLayout.VERTICAL }
        shapesRow = LinearLayout(a)
        shapesScroll = HorizontalScrollView(a).apply { isHorizontalScrollBarEnabled = false; addView(shapesRow) }
        col.addView(shapesScroll)
        caption = a.label("", 12f, a.MUTED)
        val crow = LinearLayout(a).apply { gravity = Gravity.CENTER_VERTICAL }
        crow.addView(caption, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        instrBtn = a.button(instrumentName(), 12f) { nextInstrument() }
        crow.addView(instrBtn, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, a.dp(34)).apply { leftMargin = a.dp(8) })
        col.addView(crow, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = a.dp(8) })
        barsView = BarsView(a)
        barsView.onSeek = { t -> onSeek(t) }
        barsScroll = object : ScrollView(a) {
            override fun onTouchEvent(ev: MotionEvent): Boolean {
                if (ev.action == MotionEvent.ACTION_MOVE) userScrolled = SystemClock.uptimeMillis()
                return super.onTouchEvent(ev)
            }
        }
        barsScroll.addView(barsView)
        col.addView(barsScroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = a.dp(6) })
        return col
    }

    // ---------------- contents ----------------

    private fun build() {
        val c = chords
        val tl = c?.chords ?: emptyList()
        val segs = tl.filter { it.chord != null }
        val b = beats
        if (segs.isEmpty()) {
            barsView.set(emptyList(), true, 4)
            caption.text = tr("No chords yet", "Inga ackord än")
        } else if (b != null) {
            val bt = b.fromFirstDownbeat()
            val period = (1 until bt.size).map { bt[it] - bt[it - 1] }.sorted().let { it[it.size / 2] }
            val meter = b.meter()
            // beats to the end of the song, continued at the same pace if the list stops early
            val end = segs.last().end
            val all = ArrayList<Double>(bt.toList())
            while (all.last() < end + period * meter) all += all.last() + period
            val bars = Solo.bars(Solo.simplify(tl, 0.6 * period), all.toDoubleArray(), meter)
            val shown = bars.filter { it.start < end }
            barsView.set(shown, true, meter)
            barsView.sections = Sections.find(shown).associate { it.first to Sections.name(it, sv).uppercase() }
            caption.text = tr("One box per bar of $meter beats, the parts of the song in orange. Tap a bar to play from there.",
                "En ruta per takt om $meter slag, låtens delar i orange. Tryck på en takt för att spela därifrån.")
        } else {
            barsView.setChords(Solo.simplify(segs, 1.0))
            caption.text = tr("One box per chord (the bars show when the song has a beats.json from Stämma). " +
                "Tap a chord to play from there.",
                "En ruta per ackord (takterna syns när låten har en beats.json från Stämma). " +
                "Tryck på ett ackord för att spela därifrån.")
        }
        barsView.label = { ch -> name(ch) }
        val seen = LinkedHashSet<Chord>()
        segs.forEach { s -> s.chord?.let { seen += it } }
        shapeCardsFor(seen.toList())
        numberingBtn.text = numberingName()
        keyShown = null
        effShown = null
        scaleDirty = true
    }

    private fun name(c: Chord?) = Harmony.name(c, Harmony.MIXED)

    private fun numberingName() = when (neck.numbering) {
        "minor" -> tr("From minor box 1", "Från mollbox 1")
        "caged" -> "CAGED"
        else -> tr("From the root", "Från grundtonen")
    }

    private fun nextNumbering() {
        neck.numbering = when (neck.numbering) { "root" -> "minor"; "minor" -> "caged"; else -> "root" }
        a.prefs.edit().putString("pos_numbering", neck.numbering).apply()
        numberingBtn.text = numberingName()
        neck.invalidate()
        positionChips()
    }

    private fun togglePosition(k: Int?) {
        neck.toggle(k)
        positionChips()
    }

    private fun positionChips() {
        posRow.removeAllViews()
        fun chip(text: String, on: Boolean, color: Int, click: () -> Unit) {
            val t = a.label(text, 13f, if (on) a.BG else a.TEXT, true).apply {
                gravity = Gravity.CENTER
                background = if (on) a.round(color, 16) else a.round(a.CARD_HI, 16)
                setPadding(a.dp(12), 0, a.dp(12), 0)
                setOnClickListener { click() }
            }
            posRow.addView(t, ViewGroup.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, a.dp(34)))
        }
        val n = neck.positions.size
        if (n == 0) return
        chip(tr("None", "Inga"), neck.selected.isEmpty(), a.ACCENT) { togglePosition(null) }
        chip(tr("All", "Alla"), neck.selected.size == n, a.ACCENT) { togglePosition(-1) }
        for (k in (0 until n).sortedBy { neck.rank(it) }) {
            val cells = neck.positions[k]
            val lo = cells.minOf { it.second }; val hi = cells.maxOf { it.second }
            chip("${neck.label(k)}  ·  $lo–$hi", k in neck.selected, neck.color(k)) { togglePosition(k) }
        }
    }

    private fun effective(): Triple<String, Int, List<Int>>? {
        if (scales.isEmpty()) return null
        val sc = scales[min(choice, scales.size - 1)]
        if (!sc.follow) return Triple(sc.name, sc.root!!, sc.ivs!!)
        val k = keyShown
        val cs = Solo.chordScale(curChord, k?.tonic, k?.minor ?: false) ?: followLast
        followLast = cs
        return cs
    }

    private fun showScale() {
        val sc = effective()
        effShown = sc
        val follow = scales.isNotEmpty() && scales[min(choice, scales.size - 1)].follow
        val k = keyShown
        if (sc == null) {
            scaleTitle.text = if (follow) tr("Follow the chord", "Följ ackordet") else ""
            why.text = if (follow) tr("The scale shows when the next chord comes.", "Skalan syns när nästa ackord kommer.")
                else tr("The scale shows when the key is known.", "Skalan syns när tonarten är känd.")
            neck.set(null, emptySet(), Harmony.MIXED)
            positionChips()
            return
        }
        val (nm, root, ivs) = sc
        val base = if (k != null) Solo.noteSpell(k.tonic, k.minor) else Harmony.MIXED
        val names = Solo.scaleNames(root, ivs, base)
        val blue = if (ivs == Solo.SCALES["blues scale"]) 6 else if (ivs == Solo.SCALES["major blues"]) 3 else null
        val sb = SpannableStringBuilder()
        if (follow) {
            sb.append(tr("Follow the chord: ", "Följ ackordet: "))
            sb.setSpan(ForegroundColorSpan(a.MUTED), 0, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        sb.append("${names[root]} ${Solo.scaleName(nm, sv)}   ·   ")
        for (iv in ivs) {
            val s0 = sb.length
            sb.append(names[(root + iv) % 12])
            val col = if (iv == 0) a.ACCENT else if (iv == blue) BLUE_NOTE else a.TEXT
            sb.setSpan(ForegroundColorSpan(col), s0, sb.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            sb.append("  ")
        }
        scaleTitle.text = sb
        val w = scales[min(choice, scales.size - 1)].why
        why.text = w.replaceFirstChar { it.uppercase() } + "."
        neck.set(root to ivs, Solo.chordTones(curChord), names)
        positionChips()
        // the chosen position in sight on the neck
        neck.post { neckScroll.smoothScrollTo(neck.focusX(), 0) }
    }

    private fun scaleButtons() {
        scaleRow.removeAllViews()
        scales.forEachIndexed { i, s ->
            val text = if (s.follow) tr("Follow the chord", "Följ ackordet") else {
                val sp = Solo.noteSpell(s.root!!, s.name in Solo.MINOR_SCALES)
                "${sp[s.root]} ${Solo.scaleName(s.name, sv)}"
            }
            val b = a.label(text, 13f, a.TEXT, true).apply {
                gravity = Gravity.CENTER
                setPadding(a.dp(14), 0, a.dp(14), 0)
                setOnClickListener { choice = i; scaleButtons(); showScale() }
            }
            a.setOn(b, i == choice)
            b.background = if (i == choice) a.round(a.ACCENT, 16) else a.round(a.CARD_HI, 16)
            scaleRow.addView(b, ViewGroup.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, a.dp(36)))
        }
    }

    /** Called about 30 times a second while the sheet is open. Only what changed is redrawn,
     *  and only on the page that shows, so the taps aren't kept waiting. */
    fun tick(now: Double) {
        if (!showing) return
        val len = a.player.length
        timeLbl?.text = a.fmt(a.player.pos) + "  /  " + a.fmt(len.toDouble())
        val c = chords ?: return
        val key = c.keyAt(now)
        val cur = c.at(now).first?.chord
        if (key != keyShown) {
            keyShown = key
            keyLbl.text = key?.let { tr("KEY  ", "TONART  ") + Harmony.keyName(it.tonic, it.minor, sv).uppercase() } ?: ""
            scales = if (key != null) Solo.soloScales(c.chords, key.tonic, key.minor, sv) else emptyList()
            if (choice >= scales.size) choice = 0
            scaleButtons()
            scaleDirty = true
        }
        if (cur != curChord) {
            curChord = cur
            for ((ch, card) in shapeCards) card.setOn(ch == cur, a.ACCENT, a.TEXT, a.CARD_HI, a.LINE)
            showShape(cur)
            if (!scaleDirty) {
                val eff = effective()
                if (eff != effShown) scaleDirty = true
                else if (scalesShown) neck.set(neck.scale, Solo.chordTones(cur), neck.names)
            }
        }
        if (scaleDirty && scalesShown) { scaleDirty = false; showScale() }
        val moved = barsView.setNow(now)
        if (!scalesShown) { if (moved) follow() else if (barsView.current >= 0) barsView.invalidate() }
    }

    /** The chord heard now in sight in the row of shapes. */
    private fun showShape(cur: Chord?) {
        val card = shapeCards.firstOrNull { it.first == cur }?.second ?: return
        val x = shapesScroll.scrollX
        val w = shapesScroll.width
        if (w == 0 || (card.left >= x && card.right <= x + w)) return
        shapesScroll.smoothScrollTo((card.left - (w - card.width) / 2).coerceAtLeast(0), 0)
    }

    /** Keep the bar heard now in sight, with the next row below it. */
    private fun follow(force: Boolean = false) {
        if (!force && SystemClock.uptimeMillis() - userScrolled < 5000) return
        if (!showing) return
        if (barsScroll.height == 0) { barsScroll.post { follow(true) }; return }
        val (top, bottom) = barsView.rowSpan(barsView.current) ?: return
        val h = barsScroll.height
        val y = barsScroll.scrollY
        val pitch = bottom - top
        if (top >= y && bottom + pitch <= y + h) return
        barsScroll.smoothScrollTo(0, (top - pitch).coerceAtLeast(0))
    }

    fun close() { dialog?.dismiss() }
}

/** One chord as a small guitar box with its name. */
class ShapeCard(ctx: Context, private val name: String, private val shape: GuitarShape?,
                private val piano: List<Int>? = null) : View(ctx) {
    private val d = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private var on = false
    private var accent = 0; private var text = 0; private var card = 0; private var line = 0

    fun setOn(v: Boolean, accent: Int, text: Int, card: Int, line: Int) {
        if (v == on && this.accent != 0) return
        on = v; this.accent = accent; this.text = text; this.card = card; this.line = line
        invalidate()
    }

    override fun onDraw(c: Canvas) {
        if (accent == 0) return
        val r = RectF(0f, 0f, width.toFloat(), height.toFloat())
        paint.style = Paint.Style.FILL
        paint.color = if (on) (accent and 0x00FFFFFF) or 0x30000000 else card
        c.drawRoundRect(r, 10 * d, 10 * d, paint)
        paint.style = Paint.Style.STROKE; paint.strokeWidth = d
        paint.color = if (on) accent else line
        c.drawRoundRect(RectF(d / 2, d / 2, width - d / 2, height - d / 2), 10 * d, 10 * d, paint)
        paint.style = Paint.Style.FILL
        paint.color = if (on) accent else text
        paint.typeface = Typeface.DEFAULT_BOLD
        paint.textSize = 14 * d
        paint.textAlign = Paint.Align.LEFT
        var t = name
        while (paint.measureText(t) > width - 14 * d && paint.textSize > 9 * d) paint.textSize -= d
        c.drawText(t, 8 * d, 20 * d, paint)
        if (piano != null) {
            val top = if (shape != null) height - 54 * d else 30 * d
            Piano.draw(c, paint, 8 * d, top, width - 16 * d, 46 * d, piano, accent, d)
        }
        val s = shape ?: return
        val played = s.frets.filter { it > 0 }
        val base = s.barre ?: if (played.isEmpty() || played.max() <= 4) 1 else played.min()
        val dx = 9.5f * d; val dy = 12f * d; val rows = 4
        val x0 = 14 * d; val y0 = 40 * d
        val xs = (0 until 6).map { x0 + it * dx }
        paint.style = Paint.Style.STROKE; paint.strokeWidth = d
        paint.color = (text and 0x00FFFFFF) or 0x70000000
        for (x in xs) c.drawLine(x, y0, x, y0 + rows * dy, paint)
        for (row in 0..rows) c.drawLine(xs[0], y0 + row * dy, xs[5], y0 + row * dy, paint)
        paint.style = Paint.Style.FILL
        paint.textSize = 9 * d
        paint.color = (text and 0x00FFFFFF) or 0xA0000000.toInt()
        if (base == 1) c.drawRect(xs[0], y0 - 2.5f * d, xs[5], y0, paint)
        else c.drawText("${base}fr", xs[5] + 3 * d, y0 + dy * 0.75f, paint)
        paint.textAlign = Paint.Align.CENTER
        for ((i, f) in s.frets.withIndex()) if (f <= 0) c.drawText(if (f < 0) "×" else "o", xs[i], y0 - 5 * d, paint)
        paint.color = accent
        s.barre?.let { b ->
            val idx = s.frets.indices.filter { s.frets[it] == b }
            if (idx.size > 1) {
                val y = y0 + (b - base + 0.5f) * dy
                c.drawRoundRect(RectF(xs[idx.first()] - 3.5f * d, y - 3.5f * d, xs[idx.last()] + 3.5f * d, y + 3.5f * d), 3.5f * d, 3.5f * d, paint)
            }
        }
        for ((i, f) in s.frets.withIndex()) if (f > 0 && f != s.barre) c.drawCircle(xs[i], y0 + (f - base + 0.5f) * dy, 3.5f * d, paint)
    }
}

/** The song's chords bar by bar (or chord by chord), four to a row, the one heard now lit. */
class BarsView(private val a: MainActivity) : View(a) {
    private val d = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private var bars: List<Bar> = emptyList()
    private var segs: List<ChordSeg> = emptyList()
    private var byBar = true
    private var meter = 4
    private var now = -1.0
    var current = -1; private set
    var onSeek: ((Double) -> Unit)? = null
    var label: (Chord?) -> String = { Harmony.name(it) }
    var sections: Map<Int, String> = emptyMap()
        set(v) { field = v; invalidate() }
    private val perRow = 4
    private val rowH get() = 58 * d
    private val gap get() = 6 * d

    private val count get() = if (byBar) bars.size else segs.size
    private fun startOf(i: Int) = if (byBar) bars[i].start else segs[i].start
    private fun endOf(i: Int) = if (byBar) bars[i].end else segs[i].end

    fun set(b: List<Bar>, byBar: Boolean, meter: Int) { bars = b; segs = emptyList(); this.byBar = byBar; this.meter = meter; current = -1; sections = emptyMap(); requestLayout(); invalidate() }
    fun setChords(s: List<ChordSeg>) { segs = s; bars = emptyList(); byBar = false; current = -1; sections = emptyMap(); requestLayout(); invalidate() }

    /** Returns true when the bar heard now changed. */
    fun setNow(t: Double): Boolean {
        now = t
        var cur = -1
        for (i in 0 until count) if (startOf(i) <= t && t < endOf(i)) { cur = i; break }
        val changed = cur != current
        current = cur
        if (changed) invalidate()
        return changed
    }

    fun rowSpan(i: Int): Pair<Int, Int>? {
        if (i < 0) return null
        val row = i / perRow
        val top = gap + row * (rowH + gap)
        return top.toInt() to (top + rowH + gap).toInt()
    }

    override fun onMeasure(w: Int, h: Int) {
        val rows = maxOf((count + perRow - 1) / perRow, 1)
        setMeasuredDimension(MeasureSpec.getSize(w), (rows * (rowH + gap) + gap).toInt())
    }

    private fun cell(i: Int): RectF {
        val cw = (width - gap * (perRow + 1)) / perRow
        val row = i / perRow; val col = i % perRow
        val x = gap + col * (cw + gap); val y = gap + row * (rowH + gap)
        return RectF(x, y, x + cw, y + rowH)
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.action == MotionEvent.ACTION_UP && e.eventTime - e.downTime < 400) {
            for (i in 0 until count) if (cell(i).contains(e.x, e.y)) { onSeek?.invoke(startOf(i)); return true }
        }
        return true
    }

    override fun onDraw(c: Canvas) {
        if (count == 0) return
        for (i in 0 until count) {
            val box = cell(i)
            val here = i == current
            paint.style = Paint.Style.FILL
            paint.color = if (here) (a.ACCENT and 0x00FFFFFF) or 0x26000000 else a.CARD
            c.drawRoundRect(box, 8 * d, 8 * d, paint)
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = if (here) 1.5f * d else d
            paint.color = if (here) a.ACCENT else a.LINE
            c.drawRoundRect(box, 8 * d, 8 * d, paint)
            paint.style = Paint.Style.FILL
            paint.typeface = Typeface.DEFAULT_BOLD
            paint.textAlign = Paint.Align.LEFT
            paint.textSize = 9 * d
            paint.color = a.MUTED
            val corner = if (byBar) "${i + 1}" else { val s = startOf(i).toInt(); "${s / 60}:${"%02d".format(s % 60)}" }
            c.drawText(corner, box.left + 6 * d, box.top + 12 * d, paint)
            sections[i]?.let { sec ->  // a part of the song starts here: its name, and an orange edge
                paint.color = a.ACCENT
                c.drawText(sec, box.left + 12 * d + paint.measureText(corner), box.top + 12 * d, paint)
                c.drawRoundRect(RectF(box.left + 1.5f * d, box.top + 8 * d, box.left + 4 * d, box.bottom - 8 * d), d, d, paint)
            }
            if (byBar) {
                val bw = box.width() / meter
                paint.strokeWidth = d
                for (k in 1 until meter) {  // the beats
                    val x = box.left + k * bw
                    c.drawLine(x, box.bottom - 7 * d, x, box.bottom - 3 * d, paint)
                }
                var prev: Chord? = null
                val parts = bars[i].parts
                for ((ch, first, n) in parts) {
                    val left = box.left + first * bw
                    val right = left + n * bw
                    if (first > 0) {
                        paint.color = a.LINE
                        c.drawLine(left, box.top + 15 * d, left, box.bottom - 10 * d, paint)
                    }
                    val t = if (ch != null) label(ch) else if (prev != null) "" else "–"
                    paint.textAlign = Paint.Align.CENTER
                    paint.textSize = (if (parts.size > 2) 12 else 16) * d
                    while (paint.measureText(t) > right - left - 4 * d && paint.textSize > 8 * d) paint.textSize -= d
                    paint.color = if (here) a.ACCENT else if (ch != null) a.TEXT else a.MUTED
                    c.drawText(t, (left + right) / 2, box.centerY() + 8 * d, paint)
                    prev = ch
                }
            } else {
                paint.textAlign = Paint.Align.CENTER
                paint.textSize = 16 * d
                val t = label(segs[i].chord)
                while (paint.measureText(t) > box.width() - 6 * d && paint.textSize > 8 * d) paint.textSize -= d
                paint.color = if (here) a.ACCENT else a.TEXT
                c.drawText(t, box.centerX(), box.centerY() + 6 * d, paint)
                paint.textSize = 9 * d
                paint.textAlign = Paint.Align.RIGHT
                paint.color = a.MUTED
                c.drawText("%.1f s".format(segs[i].end - segs[i].start), box.right - 6 * d, box.bottom - 5 * d, paint)
            }
            if (here && now >= 0 && endOf(i) > startOf(i)) {  // where in the bar
                val x = box.left + ((now - startOf(i)) / (endOf(i) - startOf(i))).toFloat().coerceIn(0f, 1f) * box.width()
                paint.color = a.ACCENT
                paint.strokeWidth = 2 * d
                c.drawLine(x, box.top + 3 * d, x, box.bottom - 3 * d, paint)
            }
        }
    }
}

/** A guitar neck, frets 0–17, with the notes of a scale and its fingering positions above it. */
class NeckView(private val a: MainActivity) : View(a) {
    private val d = resources.displayMetrics.density
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val frets = 17
    var scale: Pair<Int, List<Int>>? = null; private set
    private var chord: Set<Int> = emptySet()
    var names: Array<String> = Harmony.MIXED; private set
    var positions: List<Set<Pair<Int, Int>>> = emptyList(); private set
    var selected: MutableSet<Int> = mutableSetOf(); private set
    private var touched = false
    var numbering = a.prefs.getString("pos_numbering", "root") ?: "root"
    private var blue: Int? = null
    var onPosition: ((Int?) -> Unit)? = null

    private val fw get() = 46 * d
    private val left get() = 30 * d
    private val top get() = 34 * d

    override fun onMeasure(w: Int, h: Int) {
        setMeasuredDimension((left + (frets + 0.6f) * fw + 14 * d).toInt(), MeasureSpec.getSize(h))
    }

    fun set(sc: Pair<Int, List<Int>>?, chordTones: Set<Int>, names: Array<String>) {
        if (sc != scale) {
            val centers = selected.filter { it < positions.size }.map { k -> positions[k].map { it.second }.average() }
            scale = sc
            positions = emptyList()
            blue = null
            if (sc != null) {
                val (root, ivsIn) = sc
                val ivs = ivsIn.toSortedSet().toList()
                val (base, extra) = when (ivs) {
                    Solo.SCALES["blues scale"] -> listOf(0, 3, 5, 7, 10) to 6
                    Solo.SCALES["major blues"] -> listOf(0, 2, 4, 7, 9) to 3
                    else -> ivs to null
                }
                positions = Solo.scalePositions(root, base, frets).map { pos ->
                    val cells = pos.toMutableSet()
                    if (extra != null) cells += Solo.bluesExtra(root, pos, extra)
                    cells
                }
                if (extra != null) blue = (root + extra) % 12
            }
            fun mid(k: Int) = positions[k].map { it.second }.average()
            selected = if (centers.isNotEmpty() && positions.isNotEmpty())
                centers.map { c -> positions.indices.minByOrNull { kotlin.math.abs(mid(it) - c) }!! }.toMutableSet()
            else mutableSetOf()
            if (selected.isEmpty() && !touched && positions.isNotEmpty()) selected = mutableSetOf(positions.indices.minByOrNull { rank(it) }!!)
        }
        chord = chordTones
        this.names = names
        invalidate()
    }

    private fun major() = scale?.second?.contains(4) == true

    fun rank(k: Int): Int {
        val n = positions.size
        if (numbering == "caged" && n == 5) return "CAGED".indexOf(CAGED[k])
        if ((numbering == "minor" || numbering == "caged") && major()) return ((k - (if (n == 5) 4 else 5)) % n + n) % n
        return k
    }

    fun label(k: Int) = if (numbering == "caged" && positions.size == 5) CAGED[k] else "${rank(k) + 1}"

    fun color(k: Int) = POS_COLORS[rank(k) % POS_COLORS.size]

    /** k: a position on or off; -1: all on; null: all off (the whole neck). */
    fun toggle(k: Int?) {
        touched = true
        when (k) {
            null -> selected.clear()
            -1 -> selected = positions.indices.toMutableSet()
            else -> if (!selected.remove(k)) selected.add(k)
        }
        invalidate()
    }

    /** Where to scroll so the chosen position is in sight. */
    fun focusX(): Int {
        val k = selected.minByOrNull { rank(it) } ?: return 0
        val lo = positions[k].minOf { it.second }
        return (left + (lo - 1.5f).coerceAtLeast(0f) * fw).toInt()
    }

    private fun row(k: Int) = positions.indices.sortedBy { j -> positions[j].minOf { it.second } }.indexOf(k) % 2

    private fun span(cells: Set<Pair<Int, Int>>): Pair<Float, Float> {
        val lo = cells.minOf { it.second }; val hi = cells.maxOf { it.second }
        return (left + (if (lo == 0) 0f else lo - 0.4f) * fw) to (left + (hi + 0.6f) * fw)
    }

    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (e.action != MotionEvent.ACTION_UP) return true
        if (e.y > top - 2 * d) return true
        for ((k, cells) in positions.withIndex()) {
            val (x0, x1) = span(cells)
            val y = if (row(k) == 0) 2 * d else 17 * d
            if (e.x in x0..x1 && e.y >= y - 3 * d && e.y <= y + 15 * d) { onPosition?.invoke(k); return true }
        }
        return true
    }

    override fun onDraw(c: Canvas) {
        val h = height.toFloat()
        val bot = 28 * d
        val dy = (h - top - bot) / 5.9f
        val t0 = top + 0.45f * dy
        fun sx(f: Int) = left + (if (f == 0) 0.3f else f + 0.1f) * fw
        fun sy(s: Int) = t0 + s * dy  // s = 0: high e at the top, as in tab
        val nut = left + 0.6f * fw
        val end = left + (frets + 0.6f) * fw
        val yTop = sy(0) - dy * 0.45f; val yBot = sy(5) + dy * 0.45f
        paint.style = Paint.Style.FILL
        paint.color = if (a.dark) Color.parseColor("#2C3139") else Color.parseColor("#D9DDE3")
        c.drawRoundRect(RectF(nut, yTop, end, yBot), 4 * d, 4 * d, paint)
        paint.color = if (a.dark) Color.parseColor("#343A44") else Color.parseColor("#CDD2D9")
        for (fr in intArrayOf(3, 5, 7, 9, 12, 15, 17)) c.drawRect(left + (fr - 0.4f) * fw, yTop, left + (fr + 0.6f) * fw, yBot, paint)
        paint.color = if (a.dark) Color.parseColor("#646B79") else Color.parseColor("#A9B0BA")
        val mid = (sy(0) + sy(5)) / 2
        val ri = min(dy * 0.22f, 7 * d)
        for (fr in intArrayOf(3, 5, 7, 9, 15, 17)) c.drawCircle(sx(fr), mid, ri, paint)
        c.drawCircle(sx(12), mid - dy, ri, paint); c.drawCircle(sx(12), mid + dy, ri, paint)
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = 1.5f * d
        paint.color = Color.parseColor("#6E7686")
        for (f in 1..frets) { val x = left + (f + 0.6f) * fw; c.drawLine(x, yTop, x, yBot, paint) }
        paint.strokeWidth = 4 * d
        paint.color = if (a.dark) Color.parseColor("#E3E6EB") else Color.parseColor("#5E6572")
        c.drawLine(nut, yTop, nut, yBot, paint)
        for (s in 0 until 6) {
            paint.strokeWidth = (1 + s * 0.35f) * d
            paint.color = Color.parseColor("#A9B1BE")
            c.drawLine(nut, sy(s), end, sy(s), paint)
        }
        // fret numbers and string names
        paint.style = Paint.Style.FILL
        paint.typeface = Typeface.DEFAULT_BOLD
        paint.textAlign = Paint.Align.CENTER
        for (fr in 1..frets) {
            val big = fr in intArrayOf(3, 5, 7, 9, 12, 15, 17)
            paint.textSize = (if (big) 12 else 9) * d
            paint.color = if (big) a.TEXT else a.MUTED
            c.drawText("$fr", sx(fr), yBot + 18 * d, paint)
        }
        paint.textSize = 10 * d
        paint.textAlign = Paint.Align.RIGHT
        paint.color = a.TEXT
        val tuning = Guitar.TUNING.reversed()
        for ((s, pc) in tuning.withIndex()) c.drawText(Harmony.MIXED[pc], left - 8 * d, sy(s) + 4 * d, paint)
        val sc = scale ?: return
        // the positions: a bar above the neck over the frets each one reaches, in two rows
        paint.textAlign = Paint.Align.CENTER
        paint.textSize = 10 * d
        for ((k, cells) in positions.withIndex()) {
            val (x0, x1) = span(cells)
            val on = selected.isEmpty() || k in selected
            val y = if (row(k) == 0) 2 * d else 17 * d
            val col = color(k)
            paint.color = (col and 0x00FFFFFF) or ((if (on) 0xE6 else 0x40) shl 24)
            c.drawRoundRect(RectF(x0 + 2 * d, y, x1 - 2 * d, y + 12 * d), 6 * d, 6 * d, paint)
            paint.color = if (on) a.BG else a.MUTED
            c.drawText(label(k) + if (label(k).all { it.isDigit() }) "" else " shape", (x0 + x1) / 2, y + 10 * d, paint)
        }
        val (root, ivs) = sc
        val notes = ivs.map { (root + it) % 12 }.toSet()
        val sel: Set<Pair<Int, Int>>? = if (selected.isEmpty()) null else selected.filter { it < positions.size }.flatMap { positions[it] }.toSet()
        val r = minOf(dy * 0.40f, dy / 2 - 5 * d, fw * 0.36f, 14 * d)
        paint.textSize = maxOf(r * 0.95f, 9 * d)
        for ((s, openPc) in tuning.withIndex()) for (fr in 0..frets) {
            val pc = (openPc + fr) % 12
            val inScale = pc in notes; val inChord = pc in chord
            if (!inScale && !inChord) continue
            val inside = sel == null || (5 - s to fr) in sel
            val alpha = if (inside) 255 else 56
            val x = sx(fr); val y = sy(s)
            if (inScale) {
                if (inChord) {
                    paint.style = Paint.Style.STROKE
                    paint.strokeWidth = 2.5f * d
                    paint.color = Color.WHITE; paint.alpha = alpha
                    c.drawCircle(x, y, r + 3 * d, paint)
                }
                paint.style = Paint.Style.FILL
                val own = selected.sorted().filter { it < positions.size && (5 - s to fr) in positions[it] }
                if (own.isNotEmpty()) {
                    val sweep = 360f / own.size
                    own.forEachIndexed { n, k ->
                        paint.color = color(k); paint.alpha = alpha
                        c.drawArc(RectF(x - r, y - r, x + r, y + r), -90f + n * sweep, sweep, true, paint)
                    }
                    if (pc == root) {
                        paint.style = Paint.Style.STROKE; paint.strokeWidth = 3.5f * d
                        paint.color = a.ACCENT; paint.alpha = alpha
                        c.drawCircle(x, y, r - 1.75f * d, paint)
                        paint.style = Paint.Style.FILL
                    }
                } else {
                    paint.color = if (pc == root) a.ACCENT else if (pc == blue) BLUE_NOTE else Color.parseColor("#DDE1E7")
                    paint.alpha = alpha
                    c.drawCircle(x, y, r, paint)
                }
                paint.color = Color.parseColor("#15171B"); paint.alpha = alpha
                paint.textAlign = Paint.Align.CENTER
                c.drawText(names[pc], x, y + paint.textSize * 0.35f, paint)
            } else {  // a chord note outside the scale: small and hollow
                paint.style = Paint.Style.FILL
                paint.color = Color.parseColor("#2C3139"); paint.alpha = alpha
                c.drawCircle(x, y, r * 0.5f, paint)
                paint.style = Paint.Style.STROKE; paint.strokeWidth = 2 * d
                paint.color = Color.WHITE; paint.alpha = alpha
                c.drawCircle(x, y, r * 0.5f, paint)
            }
        }
        paint.alpha = 255
    }

    companion object { val CAGED = listOf("E", "D", "C", "A", "G") }
}

/** Buttons in rows that wrap onto the next line, so all of them show at once. */
class FlowRow(ctx: Context, private val gap: Int) : ViewGroup(ctx) {
    override fun onMeasure(wSpec: Int, hSpec: Int) {
        val maxW = MeasureSpec.getSize(wSpec)
        var x = 0; var y = 0; var rowH = 0
        for (i in 0 until childCount) {
            val c = getChildAt(i)
            val lp = c.layoutParams
            c.measure(getChildMeasureSpec(MeasureSpec.makeMeasureSpec(maxW, MeasureSpec.AT_MOST), 0, lp.width),
                getChildMeasureSpec(hSpec, 0, lp.height))
            if (x > 0 && x + c.measuredWidth > maxW) { x = 0; y += rowH + gap; rowH = 0 }
            x += c.measuredWidth + gap
            rowH = maxOf(rowH, c.measuredHeight)
        }
        setMeasuredDimension(maxW, if (childCount == 0) 0 else y + rowH)
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val maxW = r - l
        var x = 0; var y = 0; var rowH = 0
        for (i in 0 until childCount) {
            val c = getChildAt(i)
            if (x > 0 && x + c.measuredWidth > maxW) { x = 0; y += rowH + gap; rowH = 0 }
            c.layout(x, y, x + c.measuredWidth, y + c.measuredHeight)
            x += c.measuredWidth + gap
            rowH = maxOf(rowH, c.measuredHeight)
        }
    }
}
