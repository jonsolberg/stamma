/*
 * Stämma Player – practise along with songs split by Stämma
 * Copyright (C) 2026 Jon Solberg
 * Licensed under the GNU General Public License v3 or later. See the LICENSE file for details.
 */
package se.jonsolberg.stamma.player

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.PopupWindow
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.SeekBar
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors
import kotlin.math.roundToInt

class MainActivity : Activity() {
    internal val player = Player()
    private val handler = Handler(Looper.getMainLooper())
    private val io = Executors.newSingleThreadExecutor()
    internal val prefs by lazy { getSharedPreferences("player", MODE_PRIVATE) }
    /** The chord sheet: the chords bar by bar and scales to solo with. */
    private val chordSheet by lazy { ChordSheet(this, Lang.shown(this) == "sv") { t -> player.seek(t * player.rate) } }
    private var sheetChords: SongChords? = null
    private var sheetBeats: SongBeats? = null

    private var songs: List<Song> = emptyList()
    private var current = -1
    private var loaded: Song? = null

    private lateinit var title: TextView
    private lateinit var subtitle: TextView
    private lateinit var rows: LinearLayout
    private lateinit var transport: LinearLayout
    private lateinit var timeNow: TextView
    private lateinit var timeLen: TextView
    private lateinit var posBar: SeekBar
    private lateinit var playBtn: ImageView
    private var shownPlaying = false
    private lateinit var loopBtn: TextView
    private lateinit var aBtn: TextView
    private lateinit var bBtn: TextView
    private lateinit var speedTxt: TextView
    private lateinit var chordView: ChordView
    /** Which song the chords being found are for (a newer song makes older results stale). */
    @Volatile private var chordsFor: Song? = null
    private var dragging = false
    /** Run once when the next song has loaded (for the screenshots). */
    private var afterLoad: Runnable? = null
    private val muteBtns = ArrayList<TextView>()
    private val meters = ArrayList<Meter>()
    private val soloBtns = ArrayList<TextView>()

    // ---------------- colours ----------------
    internal var dark = true
    internal var BG = Color.parseColor("#121418")
    internal var CARD = Color.parseColor("#1C1F25")
    internal var CARD_HI = Color.parseColor("#23272E")
    internal var LINE = Color.parseColor("#2B3038")
    internal var TEXT = Color.parseColor("#ECEEF2")
    internal var MUTED = Color.parseColor("#8C94A2")

    /** "" follows the phone, or "dark" / "light". */
    private fun applyTheme() {
        val choice = prefs.getString("theme", "") ?: ""
        val night = (resources.configuration.uiMode and android.content.res.Configuration.UI_MODE_NIGHT_MASK) ==
            android.content.res.Configuration.UI_MODE_NIGHT_YES
        dark = when (choice) { "dark" -> true; "light" -> false; else -> night }
        if (!dark) {
            BG = Color.parseColor("#F3F4F6"); CARD = Color.parseColor("#FFFFFF"); CARD_HI = Color.parseColor("#ECEEF2")
            LINE = Color.parseColor("#D8DCE2"); TEXT = Color.parseColor("#1A1D23"); MUTED = Color.parseColor("#5E6572")
        }
        setTheme(if (dark) R.style.Theme_Player else R.style.Theme_Player_Light)
    }

    override fun attachBaseContext(newBase: android.content.Context) = super.attachBaseContext(Lang.wrap(newBase))
    internal val ACCENT = Color.parseColor("#F2A93B")
    private val RED = Color.parseColor("#F06A5D")

    private fun partColor(label: String): Int {
        val l = label.lowercase()
        return Color.parseColor(when {
            "backing" in l -> "#F09AB5"
            "vocal" in l || "sång" in l -> "#E8618C"
            "bass" in l || "bas" in l -> "#F2A541"
            "key" in l || "piano" in l -> "#5FB7E5"
            "guitar" in l || "gitarr" in l -> "#7CCF6A"
            "drum" in l || "trumm" in l -> "#B48CF0"
            "click" in l || "klick" in l -> "#D9DDE5"
            "mix" in l -> "#C9CED8"
            else -> "#8A95A8"
        })
    }

    internal fun dp(v: Int) = (v * resources.displayMetrics.density).roundToInt()

    internal fun round(color: Int, radius: Int = 10, stroke: Int = 0) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
        if (stroke != 0) setStroke(dp(1), stroke)
    }

    internal fun label(text: String, size: Float = 14f, color: Int = TEXT, bold: Boolean = false) = TextView(this).apply {
        this.text = text; textSize = size; setTextColor(color)
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    internal fun button(text: String, size: Float = 15f, onClick: () -> Unit) = label(text, size, TEXT, true).apply {
        gravity = Gravity.CENTER
        background = round(CARD_HI, 12)
        setPadding(dp(12), dp(8), dp(12), dp(8))
        setOnClickListener { onClick() }
    }

    internal fun tinted(res: Int, color: Int) = getDrawable(res)!!.mutate().apply { setTint(color) }

    /** A round button with only an icon. */
    private fun iconButton(res: Int, size: Int = 40, onClick: (View) -> Unit) = ImageView(this).apply {
        setImageDrawable(tinted(res, TEXT))
        scaleType = ImageView.ScaleType.CENTER
        background = round(CARD_HI, size / 2)
        contentDescription = null
        setOnClickListener { onClick(it) }
    }

    /** A rounded button with an icon and a word. */
    private fun pill(res: Int, text: String, onClick: (View) -> Unit) = label(text, 14f, TEXT, true).apply {
        val d = tinted(res, TEXT); d.setBounds(0, 0, dp(20), dp(20))
        setCompoundDrawablesRelative(d, null, null, null)
        compoundDrawablePadding = dp(8)
        gravity = Gravity.CENTER_VERTICAL
        background = round(CARD_HI, 20)
        setPadding(dp(14), 0, dp(16), 0)
        setOnClickListener { onClick(it) }
    }

    private fun themeIcon() = when (prefs.getString("theme", "")) {
        "dark" -> R.drawable.ic_theme_dark; "light" -> R.drawable.ic_theme_light; else -> R.drawable.ic_theme_auto
    }

    internal fun setOn(v: TextView, on: Boolean, color: Int = ACCENT) {
        v.background = if (on) round(color, 12) else round(CARD_HI, 12)
        v.setTextColor(if (on) BG else TEXT)
    }

    // ---------------- set-up ----------------

    override fun onCreate(savedInstanceState: Bundle?) {
        applyTheme()
        super.onCreate(savedInstanceState)
        TactusLink.init(this)
        val root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(BG) }
        root.setPadding(dp(14), dp(10), dp(14), dp(10))

        // header: song name, then the buttons
        val texts = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        title = label(getString(R.string.app_name), 22f, TEXT, true).apply { maxLines = 2 }
        subtitle = label("", 13f, MUTED)
        texts.addView(title); texts.addView(subtitle)
        texts.setOnClickListener { chooseSong() }
        root.addView(texts)
        val bar = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        bar.addView(pill(R.drawable.ic_songs, getString(R.string.songs)) { chooseSong() },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40)))
        bar.addView(pill(R.drawable.ic_open, getString(R.string.open)) { openMenu(it) },
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40)).apply { leftMargin = dp(8) })
        bar.addView(View(this), LinearLayout.LayoutParams(0, 1, 1f))
        bar.addView(iconButton(R.drawable.ic_sheet) { openSheet() }.apply {
            contentDescription = getString(R.string.chord_sheet)
        }, LinearLayout.LayoutParams(dp(40), dp(40)).apply { rightMargin = dp(8) })
        bar.addView(iconButton(themeIcon()) { cycleTheme() }, LinearLayout.LayoutParams(dp(40), dp(40)))
        bar.addView(iconButton(R.drawable.ic_more) { menu(it) }, LinearLayout.LayoutParams(dp(40), dp(40)).apply { leftMargin = dp(8) })
        root.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(12) })

        // the parts
        val scroll = ScrollView(this)
        rows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        scroll.addView(rows)
        root.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f).apply { topMargin = dp(10) })

        // transport
        transport = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; background = round(CARD, 20, if (dark) 0 else LINE) }
        transport.setPadding(dp(12), dp(10), dp(12), dp(12))
        chordView = ChordView(this, ChordView.Colors(TEXT, MUTED, ACCENT, BG, CARD_HI)).apply {
            visibility = View.GONE
            swedish = Lang.shown(this@MainActivity) == "sv"
            numbers = prefs.getBoolean("chord_numbers", false)
            onNumbers = { prefs.edit().putBoolean("chord_numbers", it).apply() }
            onSeek = { t -> player.seek(t * player.rate) }
            onLoop = { seg -> loopChord(seg) }
            instrument = prefs.getString("chord_instrument", "guitar") ?: "guitar"
        }
        transport.addView(chordView, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(86)).apply { bottomMargin = dp(6) })
        val posRow = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        timeNow = label("0:00", 13f, MUTED)
        timeLen = label("0:00", 13f, MUTED)
        posBar = SeekBar(this).apply { max = 1000 }
        posBar.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar, p: Int, user: Boolean) {
                if (user) timeNow.text = fmt(player.length * p / 1000.0)
            }
            override fun onStartTrackingTouch(s: SeekBar) { dragging = true }
            override fun onStopTrackingTouch(s: SeekBar) {
                dragging = false
                player.seek(player.length * s.progress / 1000.0)
            }
        })
        posRow.addView(timeNow, LinearLayout.LayoutParams(dp(44), ViewGroup.LayoutParams.WRAP_CONTENT))
        posRow.addView(posBar, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        posRow.addView(timeLen, LinearLayout.LayoutParams(dp(44), ViewGroup.LayoutParams.WRAP_CONTENT).apply { leftMargin = dp(4) })
        transport.addView(posRow)

        val ctl = LinearLayout(this).apply { gravity = Gravity.CENTER }
        fun add(v: View, w: Int = 52, h: Int = 48) = ctl.addView(v, LinearLayout.LayoutParams(dp(w), dp(h)).apply { leftMargin = dp(5); rightMargin = dp(5) })
        add(iconButton(R.drawable.ic_prev, 48) { step(-1) }, 48)
        add(button("−5", 15f) { player.seek(player.pos - 5 * player.rate) }.apply { background = round(CARD_HI, 24) })
        playBtn = ImageView(this).apply {
            setImageDrawable(tinted(R.drawable.ic_play, Color.parseColor("#1A1D23")))
            scaleType = ImageView.ScaleType.FIT_CENTER
            setPadding(dp(16), dp(16), dp(16), dp(16))
            background = round(ACCENT, 32)
            setOnClickListener { togglePlay() }
        }
        add(playBtn, 64, 64)
        add(button("+5", 15f) { player.seek(player.pos + 5 * player.rate) }.apply { background = round(CARD_HI, 24) })
        add(iconButton(R.drawable.ic_next, 48) { step(1) }, 48)
        transport.addView(ctl, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) })

        val row3 = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
        aBtn = button(getString(R.string.loop_start), 12f) {
            player.loopA = player.pos.toInt(); if (player.loopB <= player.loopA) player.loopB = -1; refreshLoop()
            if (!prefs.getBoolean("loop_explained", false)) { prefs.edit().putBoolean("loop_explained", true).apply(); explainLoop() }
        }
        bBtn = button(getString(R.string.loop_end), 12f) {
            val b = player.pos.toInt()
            if (player.loopA in 0 until b) { player.loopB = b; player.loopOn = true; player.seek(player.loopA.toDouble()) }
            refreshLoop()
        }
        loopBtn = button(getString(R.string.loop), 13f) {
            if (player.loopA >= 0 && player.loopB > player.loopA) player.loopOn = !player.loopOn
            else explainLoop()
            refreshLoop()
        }
        loopBtn.setOnLongClickListener { player.loopA = -1; player.loopB = -1; player.loopOn = false; refreshLoop(); true }
        for (b in listOf(aBtn, bBtn, loopBtn)) { b.setPadding(dp(4), 0, dp(4), 0); b.maxLines = 2; b.setLineSpacing(0f, 0.9f) }
        row3.addView(aBtn, LinearLayout.LayoutParams(0, dp(44), 1f))
        row3.addView(bBtn, LinearLayout.LayoutParams(0, dp(44), 1f).apply { leftMargin = dp(6) })
        row3.addView(loopBtn, LinearLayout.LayoutParams(0, dp(44), 1.15f).apply { leftMargin = dp(6); rightMargin = dp(10) })
        speedTxt = label("100 %", 14f, TEXT, true).apply { gravity = Gravity.CENTER }
        row3.addView(button("−", 16f) { setSpeed(player.speed - 0.05f) }, LinearLayout.LayoutParams(dp(40), dp(44)))
        row3.addView(speedTxt, LinearLayout.LayoutParams(dp(58), dp(44)))
        row3.addView(button("+", 16f) { setSpeed(player.speed + 0.05f) }, LinearLayout.LayoutParams(dp(40), dp(44)))
        speedTxt.setOnClickListener { setSpeed(1f) }
        transport.addView(row3, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) })
        root.addView(transport, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(10) })

        // keep clear of the status bar and the navigation buttons (Android 15 draws behind them)
        root.setOnApplyWindowInsetsListener { v, insets ->
            val bars = if (Build.VERSION.SDK_INT >= 30) insets.getInsets(android.view.WindowInsets.Type.systemBars() or android.view.WindowInsets.Type.displayCutout())
                else null
            @Suppress("DEPRECATION")
            v.setPadding(dp(14), dp(10) + (bars?.top ?: insets.systemWindowInsetTop),
                dp(14), dp(10) + (bars?.bottom ?: insets.systemWindowInsetBottom))
            insets
        }
        setContentView(root)
        window.statusBarColor = BG
        window.navigationBarColor = BG
        if (Build.VERSION.SDK_INT >= 30) {
            val f = android.view.WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or
                android.view.WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            window.insetsController?.setSystemBarsAppearance(if (dark) 0 else f, f)
        } else if (!dark) {
            @Suppress("DEPRECATION")
            window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        }
        player.onEnd = { handler.post { refreshPlay() } }
        if (BuildConfig.DEBUG && intent.getBooleanExtra("demo", false)) {
            intent.getStringExtra("instrument")?.let { prefs.edit().putString("chord_instrument", it).apply(); chordView.instrument = it }
            demo(intent.getStringExtra("shot") ?: "mixer")
        }
        else { restore(); handleIntent(intent) }
        handler.post(ticker)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleIntent(intent)
    }

    override fun onPause() {
        super.onPause()
        saveMix()
    }

    override fun onDestroy() {
        super.onDestroy()
        handler.removeCallbacks(ticker)
        player.stop()
    }

    private val ticker = object : Runnable {
        override fun run() {
            if (chordSheet.showing) {
                chordSheet.tick(player.pos / player.rate)
                if (shownPlaying != player.playing) refreshPlay()
                handler.postDelayed(this, 33)
                return
            }
            val len = player.length
            if (!dragging) {
                timeNow.text = fmt(player.pos)
                posBar.progress = if (len > 0) (player.pos * 1000 / len).toInt() else 0
            }
            timeLen.text = fmt(len.toDouble())
            if (chordView.visibility == View.VISIBLE) chordView.tick(player.pos / player.rate)
            if (shownPlaying != player.playing) refreshPlay()
            val lv = player.levels
            meters.forEachIndexed { i, m -> m.set(if (player.playing) lv.getOrElse(i) { 0f } else 0f) }
            handler.postDelayed(this, 33)
        }
    }

    internal fun fmt(frames: Double): String {
        val s = (frames / player.rate).toInt().coerceAtLeast(0)
        return "${s / 60}:${"%02d".format(s % 60)}"
    }

    private fun toast(s: String) = Toast.makeText(this, s, Toast.LENGTH_LONG).show()

    // ---------------- playing ----------------

    /** Guitar, piano or both was chosen on the chord sheet. */
    internal fun instrumentChanged(mode: String) { chordView.instrument = mode }

    internal fun togglePlay() {
        if (loaded == null) { openMenuHint(); return }
        player.playing = !player.playing
        refreshPlay()
    }

    private fun refreshPlay() {
        shownPlaying = player.playing
        playBtn.setImageDrawable(tinted(if (player.playing) R.drawable.ic_pause else R.drawable.ic_play, Color.parseColor("#1A1D23")))
        if (player.playing) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        chordSheet.refreshPlay(player.playing)
        tellTactus()
    }

    /** The song's tempo (at the current speed) and play/stop to Tactus on a Garmin watch. */
    private fun tellTactus() {
        val bpm = songs.getOrNull(current)?.bpm ?: return
        TactusLink.send(bpm * player.speed, "", player.playing)
    }

    /** Long-press on a chord: repeat it, or with a loop already on, stretch the loop to it. */
    private fun loopChord(seg: ChordSeg) {
        val a = (seg.start * player.rate).toInt(); val b = (seg.end * player.rate).toInt()
        if (player.loopOn && player.loopA >= 0 && player.loopB > player.loopA) {
            player.loopA = minOf(player.loopA, a); player.loopB = maxOf(player.loopB, b)
        } else {
            player.loopA = a; player.loopB = b; player.loopOn = true
            player.seek(a.toDouble())
        }
        refreshLoop()
    }

    private fun refreshLoop() {
        setOn(aBtn, player.loopA >= 0)
        setOn(bBtn, player.loopB > player.loopA && player.loopA >= 0)
        setOn(loopBtn, player.loopOn)
    }

    private fun setSpeed(v: Float) {
        player.speed = ((v * 20).roundToInt() / 20f).coerceIn(0.5f, 1.25f)
        speedTxt.text = "${(player.speed * 100).roundToInt()} %"
        speedTxt.setTextColor(if (player.speed == 1f) TEXT else ACCENT)
        tellTactus()
    }

    private fun step(d: Int) {
        if (songs.isEmpty()) return
        // back: to the start of the song first, if it has played a few seconds
        if (d < 0 && player.pos > 3 * player.rate) { player.seek(0.0); return }
        val next = current + d
        if (next in songs.indices) loadSong(next, player.playing)
    }

    // ---------------- songs ----------------

    private fun restore() {
        try {
            val a = JSONArray(prefs.getString("library", "[]"))
            songs = (0 until a.length()).map { Song.fromJson(a.getJSONObject(it)) }
        } catch (_: Exception) { songs = emptyList() }
        val cur = prefs.getInt("current", 0)
        if (songs.isNotEmpty()) loadSong(cur.coerceIn(0, songs.size - 1), false) else showEmpty()
    }

    private fun saveLibrary() {
        prefs.edit().putString("library", JSONArray().apply { songs.forEach { put(it.toJson()) } }.toString())
            .putInt("current", current).apply()
    }

    private fun showEmpty() {
        rows.removeAllViews()
        title.text = getString(R.string.app_name)
        subtitle.text = ""
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER_HORIZONTAL }
        box.setPadding(dp(8), dp(40), dp(8), dp(8))
        box.addView(label(getString(R.string.empty_title), 18f, TEXT, true).apply { gravity = Gravity.CENTER })
        box.addView(label(getString(R.string.empty_text), 14f, MUTED).apply { gravity = Gravity.CENTER; setPadding(0, dp(8), 0, dp(20)) })
        box.addView(button(getString(R.string.open_folder)) { openFolder() }, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)))
        box.addView(button(getString(R.string.open_files)) { openFiles() }, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)).apply { topMargin = dp(10) })
        rows.addView(box)
    }


    // -- dialogs and menus in the app's own colours --------------------------------------

    private val DARK_TEXT = Color.parseColor("#1A1D23")

    internal fun pressable(v: View) {
        val a = obtainStyledAttributes(intArrayOf(android.R.attr.selectableItemBackground))
        v.foreground = a.getDrawable(0); a.recycle()
        v.isClickable = true
    }

    /** A rounded card over the app, with an optional title; [build] fills it. */
    private fun sheet(title: String?, cancelable: Boolean = true, build: (LinearLayout, Dialog) -> Unit): Dialog {
        val d = Dialog(this)
        d.requestWindowFeature(android.view.Window.FEATURE_NO_TITLE)
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = round(CARD, 24, if (dark) LINE else 0)
            setPadding(dp(22), dp(20), dp(22), dp(16))
        }
        if (title != null) box.addView(label(title, 19f, TEXT, true),
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(14) })
        build(box, d)
        d.setContentView(box)
        d.setCancelable(cancelable)
        d.window?.apply {
            setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
            setLayout((resources.displayMetrics.widthPixels * 0.88f).toInt().coerceAtMost(dp(480)), ViewGroup.LayoutParams.WRAP_CONTENT)
            setDimAmount(if (dark) 0.6f else 0.35f)
        }
        d.show()
        return d
    }

    /** Rows to pick one from; the current one is marked. */
    private fun choices(box: LinearLayout, d: Dialog, items: List<Pair<String, String?>>, selected: Int, onPick: (Int) -> Unit) {
        val list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        items.forEachIndexed { i, (main, sub) ->
            val on = i == selected
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL
                background = round(if (on) CARD_HI else Color.TRANSPARENT, 14)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
            pressable(row)
            row.addView(View(this).apply { background = round(if (on) ACCENT else LINE, 5) },
                LinearLayout.LayoutParams(dp(10), dp(10)).apply { rightMargin = dp(14) })
            val texts = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            texts.addView(label(main, 16f, TEXT, on))
            if (!sub.isNullOrEmpty()) texts.addView(label(sub, 13f, MUTED))
            row.addView(texts, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            row.setOnClickListener { d.dismiss(); onPick(i) }
            list.addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = if (i == 0) 0 else dp(4) })
        }
        val maxH = (resources.displayMetrics.heightPixels * 0.55f).toInt()
        val scroll = object : ScrollView(this) {
            override fun onMeasure(w: Int, h: Int) = super.onMeasure(w, View.MeasureSpec.makeMeasureSpec(maxH, View.MeasureSpec.AT_MOST))
        }
        scroll.addView(list)
        box.addView(scroll, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        if (selected in items.indices) scroll.post { scroll.scrollTo(0, list.getChildAt(selected).top - dp(40)) }
    }

    /** Buttons at the bottom of a card: the last one is the main one. */
    private fun actions(box: LinearLayout, d: Dialog, vararg items: Pair<String, (() -> Unit)?>) {
        // more than two buttons: one under the other, full width, so no word is cut or wrapped
        val stacked = items.size > 2
        val row = LinearLayout(this).apply {
            orientation = if (stacked) LinearLayout.VERTICAL else LinearLayout.HORIZONTAL; gravity = Gravity.END
        }
        items.forEachIndexed { i, (text, act) ->
            val main = i == items.size - 1
            val b = label(text, 14f, if (main) DARK_TEXT else TEXT, true).apply {
                gravity = Gravity.CENTER
                background = round(if (main) ACCENT else CARD_HI, 20)
                setPadding(dp(18), 0, dp(18), 0)
                maxLines = 1
                setOnClickListener { d.dismiss(); act?.invoke() }
            }
            row.addView(b, if (stacked) LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(44)).apply { topMargin = if (i == 0) 0 else dp(8) }
                else LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(40)).apply { leftMargin = dp(8) })
        }
        box.addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(18) })
    }

    private fun message(title: String, text: String, vararg buttons: Pair<String, (() -> Unit)?>) = sheet(title) { box, d ->
        box.addView(label(text, 15f, TEXT).apply { setLineSpacing(0f, 1.2f) })
        actions(box, d, *(if (buttons.isEmpty()) arrayOf<Pair<String, (() -> Unit)?>>(getString(android.R.string.ok) to null) else buttons))
    }

    /** A small menu under a button. */
    private fun popup(anchor: View, vararg items: Pair<String, () -> Unit>) {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = round(if (dark) CARD_HI else CARD, 16, LINE)
            setPadding(dp(6), dp(6), dp(6), dp(6))
        }
        val w = PopupWindow(box, ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, true)
        for ((text, act) in items) {
            val t = label(text, 15f, TEXT).apply {
                gravity = Gravity.CENTER_VERTICAL; minWidth = dp(200)
                setPadding(dp(14), 0, dp(14), 0)
                background = round(Color.TRANSPARENT, 12)
                setOnClickListener { w.dismiss(); act() }
            }
            pressable(t)
            box.addView(t, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(46)))
        }
        w.elevation = dp(10).toFloat()
        w.setBackgroundDrawable(android.graphics.drawable.ColorDrawable(Color.TRANSPARENT))
        w.showAsDropDown(anchor, 0, dp(6))
    }

    private fun openMenuHint() = toast(getString(R.string.empty_text))

    private fun chooseSong() {
        if (songs.isEmpty()) { openMenuHint(); return }
        val items = songs.map { s -> s.title to s.bpm?.let { bpmText(it) } }
        sheet(getString(R.string.songs)) { box, d ->
            choices(box, d, items, current) { which -> if (which != current) loadSong(which, false) }
            actions(box, d, getString(R.string.close) to null)
        }
    }

    private fun bpmText(b: Float) = if (b == b.roundToInt().toFloat()) "${b.roundToInt()} BPM" else "$b BPM"

    private fun menu(anchor: View) = popup(anchor,
        getString(R.string.reset_mix) to { resetMix() },
        getString(R.string.language) to { chooseLanguage() },
        getString(R.string.about) to { about() })

    private fun openMenu(anchor: View) = popup(anchor,
        getString(R.string.open_folder) to { openFolder() },
        getString(R.string.open_files) to { openFiles() })

    /** Automatic → dark → light → automatic. */
    private fun cycleTheme() {
        val keys = arrayOf("", "dark", "light")
        val names = arrayOf(R.string.auto, R.string.dark, R.string.light)
        val next = (keys.indexOf(prefs.getString("theme", "") ?: "").coerceAtLeast(0) + 1) % keys.size
        saveMix()
        prefs.edit().putString("theme", keys[next]).commit()
        Toast.makeText(this, getString(R.string.theme) + ": " + getString(names[next]), Toast.LENGTH_SHORT).show()
        recreate()
    }

    private fun chooseTheme() {
        val keys = arrayOf("", "dark", "light")
        val names = arrayOf(getString(R.string.auto), getString(R.string.dark), getString(R.string.light))
        val cur = keys.indexOf(prefs.getString("theme", "") ?: "").coerceAtLeast(0)
        sheet(getString(R.string.theme)) { box, d ->
            choices(box, d, names.map { it to null }, cur) { which ->
                if (which != cur) { saveMix(); prefs.edit().putString("theme", keys[which]).commit(); recreate() }
            }
        }
    }

    private fun chooseLanguage() {
        val keys = arrayOf("", "sv", "en")
        val names = arrayOf(getString(R.string.auto), "Svenska", "English")
        val cur = keys.indexOf(Lang.current(this)).coerceAtLeast(0)
        sheet(getString(R.string.language)) { box, d ->
            choices(box, d, names.map { it to null }, cur) { which -> if (which != cur) { saveMix(); Lang.set(this, keys[which]) } }
        }
    }

    private fun explainLoop() {
        message(getString(R.string.loop_title), getString(R.string.loop_explain))
    }

    private fun about() {
        val v = try { packageManager.getPackageInfo(packageName, 0).versionName } catch (_: Exception) { "" }
        message("${getString(R.string.app_name)} $v", getString(R.string.about_text),
            "GitHub" to { openUrl("https://github.com/jonsolberg/stamma") },
            getString(R.string.support) to { openUrl("https://ko-fi.com/jonsolberg") },
            getString(R.string.close) to null)
    }

    private fun openUrl(u: String) {
        try { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(u))) } catch (_: ActivityNotFoundException) { }
    }

    private fun openFolder() = start(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE), REQ_TREE)

    private fun openFiles() = start(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
        .putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("audio/*", "application/zip", "application/x-zip-compressed"))
        .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), REQ_FILES)

    private fun start(i: Intent, req: Int) {
        try {
            @Suppress("DEPRECATION")
            startActivityForResult(i, req)
        } catch (_: ActivityNotFoundException) { toast(getString(R.string.no_file_app)) }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK || data == null) return
        when (requestCode) {
            REQ_TREE -> data.data?.let { uri ->
                keep(uri)
                find { Library.fromTree(this, uri) }
            }
            REQ_FILES -> {
                val uris = ArrayList<Uri>()
                data.clipData?.let { c -> for (i in 0 until c.itemCount) uris += c.getItemAt(i).uri }
                if (uris.isEmpty()) data.data?.let { uris += it }
                uris.forEach { keep(it) }
                find { Library.fromFiles(this, uris) }
            }
        }
    }

    private fun handleIntent(i: Intent?) {
        val uri = when (i?.action) {
            Intent.ACTION_VIEW -> i.data
            Intent.ACTION_SEND -> if (Build.VERSION.SDK_INT >= 33) i.getParcelableExtra(Intent.EXTRA_STREAM, Uri::class.java)
                else @Suppress("DEPRECATION") i.getParcelableExtra(Intent.EXTRA_STREAM)
            else -> null
        } ?: return
        setIntent(Intent())
        find { Library.fromZip(this, uri, Library.displayName(this, uri) ?: "Stämma.zip") }
    }

    /** Keeps the permission to read a picked file or folder after the app restarts. */
    private fun keep(uri: Uri) {
        try { contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) { }
    }

    /** Looks for songs in the background, then makes them the list of songs. */
    private fun find(work: () -> List<Song>) {
        val dlg = progress(getString(R.string.finding))
        io.execute {
            val found = try { work() } catch (e: Exception) { handler.post { toast(e.message ?: e.toString()) }; emptyList() }
            handler.post {
                dlg.dismiss()
                if (found.isEmpty()) { toast(getString(R.string.no_audio)); return@post }
                player.playing = false
                songs = found
                current = -1
                loadSong(0, false)
            }
        }
    }

    private fun progress(text: String): Dialog = sheet(text, cancelable = false) { box, _ ->
        val bar = ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal).apply {
            max = 1000; isIndeterminate = true
            val acc = android.content.res.ColorStateList.valueOf(ACCENT)
            progressTintList = acc; indeterminateTintList = acc
            progressBackgroundTintList = android.content.res.ColorStateList.valueOf(LINE)
        }
        box.addView(bar, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(8) })
    }

    /** Decodes the song's parts (once; kept in the cache) and puts them on the mixer. */
    private fun loadSong(index: Int, play: Boolean) {
        saveMix()
        val song = songs[index]
        val dlg = progress(getString(R.string.loading, song.title))
        val bar = (dlg.window?.decorView as? ViewGroup)?.let { findBar(it) }
        player.playing = false
        io.execute {
            try {
                val dir = File(cacheDir, "songs/${song.key}")
                val done = File(dir, "rate")
                var rate = done.takeIf { it.exists() }?.readText()?.trim()?.toIntOrNull() ?: 0
                if (rate == 0) {
                    // the parts are decoded side by side (MP3 and FLAC take a while), all at 44.1 kHz
                    dir.deleteRecursively(); dir.mkdirs()
                    rate = 44100
                    val n = song.parts.size
                    val prog = FloatArray(n)
                    val pool = Executors.newFixedThreadPool(Runtime.getRuntime().availableProcessors().coerceIn(2, 6))
                    try {
                        val jobs = song.parts.mapIndexed { i, p ->
                            pool.submit {
                                decodeToPcm(this, p.uri, p.fileName, File(dir, "$i.pcm"), rate) { f ->
                                    prog[i] = f
                                    val total = prog.sum() / n
                                    handler.post { bar?.isIndeterminate = false; bar?.progress = (total * 1000).toInt() }
                                }
                                prog[i] = 1f
                            }
                        }
                        jobs.forEach { it.get() }
                    } finally {
                        pool.shutdown()
                    }
                    done.writeText(rate.toString())
                }
                dir.setLastModified(System.currentTimeMillis())
                trimCache(dir)
                val tracks = song.parts.mapIndexed { i, p -> Track(p.label, File(dir, "$i.pcm")) }
                handler.post {
                    dlg.dismiss()
                    player.load(tracks, rate)
                    current = index
                    loaded = song
                    saveLibrary()
                    showSong(song)
                    loadMix(song)
                    loadChords(song, dir, tracks, rate)
                    if (play) { player.playing = true }
                    refreshPlay(); refreshLoop()
                    afterLoad?.let { r -> afterLoad = null; r.run() }
                }
            } catch (e: Exception) {
                handler.post { dlg.dismiss(); toast(getString(R.string.load_failed, e.message ?: e.toString())) }
            }
        }
    }

    /**
     * The song's chords: the chords.json Stämma saved with it, else found here once from the
     * bass and the chord instruments (kept with the song's cached audio).
     */
    private fun loadChords(song: Song, dir: File, tracks: List<Track>, rate: Int) {
        chordsFor = song
        chordView.chords = null
        sheetChords = null
        sheetBeats = null
        chordSheet.setSong(null, null)
        chordView.message = getString(R.string.chords_finding)
        chordView.visibility = View.VISIBLE
        Thread {
            val cache = File(dir, Library.CHORDS)
            var found: SongChords? = null
            try {
                song.chords?.let { u -> contentResolver.openInputStream(u)?.use { found = SongChords.fromJson(it.reader().readText()) } }
            } catch (_: Exception) { }
            if (found == null && cache.exists()) found = SongChords.fromJson(cache.readText())
            var beats: SongBeats? = null
            try {  // the beats Stämma found on the PC, for the bars on the chord sheet
                song.beats?.let { u -> contentResolver.openInputStream(u)?.use { beats = SongBeats.fromJson(it.reader().readText()) } }
            } catch (_: Exception) { }
            if (found == null) {
                try {
                    val labels = tracks.map { it.name.lowercase() }
                    val bassIdx = labels.indices.filter { labels[it] == "bass" }
                    var harmIdx = labels.indices.filter { labels[it] in HARMONY || labels[it].startsWith("guitar") }
                    if (harmIdx.isEmpty()) harmIdx = labels.indices.filter { labels[it] == "mix" }
                    if (harmIdx.isEmpty()) harmIdx = labels.indices.toList()
                    val harm = halfRate(tracks, harmIdx, filter = true)
                    val bass = if (bassIdx.isEmpty()) null else halfRate(tracks, bassIdx, filter = false)
                    if (chordsFor === song) {
                        found = ChordFinder(rate / 2).find(harm, bass)
                        cache.writeText(found!!.toJson())
                    }
                } catch (e: Throwable) { android.util.Log.w("StammaPlayer", "chords", e) }
            }
            val result = found
            handler.post {
                if (chordsFor !== song) return@post
                chordView.message = ""
                if (result == null || result.chords.none { it.chord != null }) chordView.visibility = View.GONE
                else chordView.chords = result
                sheetChords = result
                sheetBeats = beats
                chordSheet.setSong(result, beats)
            }
        }.apply { priority = Thread.MIN_PRIORITY }.start()
    }

    /** The parts [idx] mixed to mono at half the rate (with a low-pass first when [filter]). */
    private fun halfRate(tracks: List<Track>, idx: List<Int>, filter: Boolean): FloatArray {
        val frames = idx.maxOf { tracks[it].frames }
        val out = FloatArray(frames / 2)
        val k = 1f / (32768f * idx.size)
        fun mono(f: Int): Float {
            var s = 0
            for (t in idx) { val tr = tracks[t]; if (f < tr.frames) s += tr.pcm.get(f * 2) + tr.pcm.get(f * 2 + 1) }
            return s * k * 0.5f
        }
        if (!filter) {
            for (o in out.indices) out[o] = (mono(o * 2) + mono(o * 2 + 1)) * 0.5f
            return out
        }
        // a half-band low-pass (31 taps): mix once, then filter
        val x = FloatArray(frames) { mono(it) }
        val taps = 31; val half = taps / 2
        val h = FloatArray(taps) { i ->
            val m = i - half
            val sinc = if (m == 0) 0.5 else kotlin.math.sin(Math.PI * 0.5 * m) / (Math.PI * m)
            (sinc * (0.54 - 0.46 * kotlin.math.cos(2 * Math.PI * i / (taps - 1)))).toFloat()
        }
        for (o in out.indices) {
            val c = o * 2
            var s = 0f
            for (i in 0 until taps) { val j = c + i - half; if (j in 0 until frames) s += x[j] * h[i] }
            out[o] = s
        }
        return out
    }

    private fun findBar(v: ViewGroup): ProgressBar? {
        for (i in 0 until v.childCount) {
            val c = v.getChildAt(i)
            if (c is ProgressBar) return c
            if (c is ViewGroup) findBar(c)?.let { return it }
        }
        return null
    }

    /** Keeps the decoded audio of the last few songs only. */
    private fun trimCache(keep: File) {
        val all = File(cacheDir, "songs").listFiles()?.sortedByDescending { it.lastModified() } ?: return
        all.drop(3).filter { it != keep }.forEach { it.deleteRecursively() }
    }

    // ---------------- the mixer ----------------

    private fun showSong(song: Song) {
        title.text = song.title
        val pos = getString(R.string.song_of, current + 1, songs.size)
        subtitle.text = listOfNotNull(song.bpm?.let { bpmText(it) }, if (songs.size > 1) pos else null).joinToString("  ·  ")
        rows.removeAllViews(); muteBtns.clear(); soloBtns.clear(); meters.clear()
        song.parts.forEachIndexed { i, p -> rows.addView(partRow(i, p.label)) }
    }

    private fun partRow(i: Int, name: String): View {
        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL; background = round(CARD, 16, if (dark) 0 else LINE) }
        row.setPadding(dp(12), dp(8), dp(10), dp(8))
        val pc = partColor(name)
        val meter = Meter(this, pc, LINE)
        meters += meter
        row.addView(meter, LinearLayout.LayoutParams(dp(7), dp(34)))
        row.addView(label(name, 14f, TEXT, true).apply { maxLines = 1 },
            LinearLayout.LayoutParams(dp(92), ViewGroup.LayoutParams.WRAP_CONTENT).apply { leftMargin = dp(8) })
        val vol = SeekBar(this).apply {
            max = 100; progress = (player.volume.getOrElse(i) { 0.75f } * 100).toInt()
            progressTintList = android.content.res.ColorStateList.valueOf(pc)
            thumbTintList = android.content.res.ColorStateList.valueOf(pc)
            progressBackgroundTintList = android.content.res.ColorStateList.valueOf(LINE)
        }
        vol.setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
            override fun onProgressChanged(s: SeekBar, p: Int, user: Boolean) {
                if (!user) return
                val v = player.volume.copyOf(); if (i < v.size) v[i] = p / 100f; player.volume = v
            }
            override fun onStartTrackingTouch(s: SeekBar) {}
            override fun onStopTrackingTouch(s: SeekBar) {}
        })
        vol.tag = "vol"
        row.addView(vol, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        val m = button("M", 13f) {
            val a = player.mute.copyOf(); if (i < a.size) a[i] = !a[i]; player.mute = a; refreshMixButtons()
        }
        val s = button("S", 13f) {
            val a = player.solo.copyOf(); if (i < a.size) a[i] = !a[i]; player.solo = a; refreshMixButtons()
        }
        // long-press solo: hear only this part, at once
        s.setOnLongClickListener {
            player.solo = BooleanArray(player.solo.size) { it == i }; refreshMixButtons(); true
        }
        muteBtns += m; soloBtns += s
        row.addView(m, LinearLayout.LayoutParams(dp(38), dp(38)).apply { leftMargin = dp(4) })
        row.addView(s, LinearLayout.LayoutParams(dp(38), dp(38)).apply { leftMargin = dp(6) })
        row.layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(8) }
        return row
    }

    private fun refreshMixButtons() {
        val anySolo = player.solo.any { it }
        muteBtns.forEachIndexed { i, b -> setOn(b, player.mute.getOrElse(i) { false }, RED) }
        soloBtns.forEachIndexed { i, b -> setOn(b, player.solo.getOrElse(i) { false }) }
        for (i in 0 until rows.childCount) {
            val audible = if (anySolo) player.solo.getOrElse(i) { false } else !player.mute.getOrElse(i) { false }
            rows.getChildAt(i).alpha = if (audible) 1f else 0.5f
        }
    }

    private fun refreshFaders() {
        for (i in 0 until rows.childCount) {
            val row = rows.getChildAt(i) as? ViewGroup ?: continue
            for (k in 0 until row.childCount) {
                val v = row.getChildAt(k)
                if (v is SeekBar) v.progress = (player.volume.getOrElse(i) { 0.75f } * 100).toInt()
            }
        }
    }

    private fun saveMix() {
        val s = loaded ?: return
        val o = JSONObject()
            .put("volume", JSONArray().apply { player.volume.forEach { put(it.toDouble()) } })
            .put("mute", JSONArray().apply { player.mute.forEach { put(it) } })
            .put("solo", JSONArray().apply { player.solo.forEach { put(it) } })
            .put("speed", player.speed.toDouble())
        prefs.edit().putString("mix_${s.key}", o.toString()).apply()
    }

    private fun loadMix(song: Song) {
        val n = song.parts.size
        // the mix starts muted when there are parts, so you hear the parts
        val mute = BooleanArray(n) { song.parts[it].label.equals("Mix", true) && n > 1 }
        val vol = FloatArray(n) { 0.75f }
        val solo = BooleanArray(n)
        var speed = 1f
        prefs.getString("mix_${song.key}", null)?.let {
            try {
                val o = JSONObject(it)
                o.optJSONArray("volume")?.let { a -> for (i in 0 until minOf(n, a.length())) vol[i] = a.getDouble(i).toFloat() }
                o.optJSONArray("mute")?.let { a -> for (i in 0 until minOf(n, a.length())) mute[i] = a.getBoolean(i) }
                o.optJSONArray("solo")?.let { a -> for (i in 0 until minOf(n, a.length())) solo[i] = a.getBoolean(i) }
                speed = o.optDouble("speed", 1.0).toFloat()
            } catch (_: Exception) { }
        }
        player.volume = vol; player.mute = mute; player.solo = solo
        setSpeed(speed)
        refreshFaders(); refreshMixButtons()
    }

    private fun resetMix() {
        val s = loaded ?: return
        prefs.edit().remove("mix_${s.key}").apply()
        loadMix(s)
    }

    // ---------------- screenshots (debug builds only) ----------------

    private fun openSheet() {
        if (sheetChords == null) { toast(getString(R.string.sheet_none)); return }
        chordSheet.open()
    }

    /** Makes a made-up album of three songs and shows [shot]: "empty", "mixer", "songs", "sheet" or "scales". */
    private fun demo(shot: String) {
        if (shot == "empty") { showEmpty(); return }
        val album = File(filesDir, "demo/The Demo Band – First Light").apply { deleteRecursively(); mkdirs() }
        val parts = listOf("Mix", "Lead vocal", "Backing vocals", "Bass", "Keys", "Guitar L", "Guitar C", "Guitar R", "Drums", "Other")
        val list = listOf("Morning Song" to 124, "Paper Boats" to 92, "Northbound" to 140).map { (title, bpm) ->
            val dir = File(album, "$title $bpm BPM").apply { mkdirs() }
            // made-up chords: a bar each of C, G, A minor and F
            val bar = 4 * 60.0 / bpm
            val prog = listOf(Chord(0, ""), Chord(7, ""), Chord(9, "m"), Chord(5, ""))
            val segs = (0 until (60 / bar).toInt() / 4 * 4 - 3).map { i -> ChordSeg(i * bar, (i + 1) * bar, prog[i % 4]) }
            val json = File(dir, Library.CHORDS).apply { writeText(SongChords(segs, Harmony.findKeys(segs), true).toJson()) }
            val beatJson = File(dir, Library.BEATS).apply {
                val n = (60.0 * bpm / 60).toInt()
                val bt = (0 until n).map { it * 60.0 / bpm }
                writeText(org.json.JSONObject().put("version", 1).put("beats", org.json.JSONArray(bt))
                    .put("downbeats", org.json.JSONArray(bt.filterIndexed { i, _ -> i % 4 == 0 })).toString())
            }
            Song("$title $bpm BPM", parts.mapIndexed { i, p ->
                val f = File(dir, "%02d %s %d BPM.wav".format(i + 1, p, bpm))
                demoWav(f, i, bpm)
                Part(f.name, Uri.fromFile(f))
            }, Uri.fromFile(json), Uri.fromFile(beatJson))
        }
        songs = list
        player.onEnd = null
        val after = Runnable {
            val n = parts.size
            player.volume = FloatArray(n) { listOf(0.75f, 0.75f, 0.6f, 0.9f, 0.55f, 0.7f, 0.75f, 0.7f, 0.85f, 0.5f)[it] }
            player.mute = BooleanArray(n) { it == 0 || it == 1 }   // the mix and the lead vocal off: sing along
            player.solo = BooleanArray(n)
            refreshFaders(); refreshMixButtons()
            player.seek(31.0 * player.rate)
            player.loopA = (24 * player.rate); player.loopB = (40 * player.rate); player.loopOn = true
            setSpeed(0.9f)
            refreshLoop()
            if (shot == "songs") chooseSong() else { player.playing = true; refreshPlay() }
            if (shot == "sheet" || shot == "scales") {
                prefs.edit().putBoolean("sheet_scales", shot == "scales").apply()
                handler.postDelayed({ openSheet() }, 2500)
            }
        }
        afterLoad = after
        loadSong(0, false)
    }

    /** A few minutes of quiet made-up audio, enough to show the mixer. */
    private fun demoWav(f: File, part: Int, bpm: Int) {
        val rate = 44100
        val secs = 60
        val frames = rate * secs
        f.outputStream().buffered(1 shl 16).use { os ->
            val hdr = java.nio.ByteBuffer.allocate(44).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            hdr.put("RIFF".toByteArray()).putInt(36 + frames * 4).put("WAVE".toByteArray())
            hdr.put("fmt ".toByteArray()).putInt(16).putShort(1).putShort(2).putInt(rate).putInt(rate * 4).putShort(4).putShort(16)
            hdr.put("data".toByteArray()).putInt(frames * 4)
            os.write(hdr.array())
            val buf = java.nio.ByteBuffer.allocate(4096 * 4).order(java.nio.ByteOrder.LITTLE_ENDIAN)
            val freq = 110.0 * (1 + part % 5)
            val beat = rate * 60.0 / bpm
            for (i in 0 until frames) {
                val env = kotlin.math.exp(-((i % beat) / beat) * 4)
                val v = (kotlin.math.sin(2 * Math.PI * freq * i / rate) * env * 2000).toInt().toShort()
                buf.putShort(v); buf.putShort(v)
                if (!buf.hasRemaining()) { os.write(buf.array()); buf.clear() }
            }
            os.write(buf.array(), 0, buf.position())
        }
    }

    companion object {
        val HARMONY = setOf("keys", "other", "guitar")
        const val REQ_TREE = 1
        const val REQ_FILES = 2
    }
}

/** A level meter like Stämma's on Windows: segments that light up from the bottom, in the part's colour. */
class Meter(ctx: android.content.Context, private val color: Int, private val off: Int) : View(ctx) {
    private var level = 0f
    private val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)

    fun set(v: Float) {
        // fast up, slow down, on a dB scale
        val db = if (v > 0f) 20f * kotlin.math.log10(v) else -60f
        val x = ((db + 48f) / 48f).coerceIn(0f, 1f)
        val next = if (x > level) x else maxOf(x, level - 0.04f)
        if (kotlin.math.abs(next - level) > 0.005f) { level = next; invalidate() }
    }

    override fun onDraw(c: android.graphics.Canvas) {
        val segs = 10
        val gap = height * 0.04f
        val h = (height - gap * (segs - 1)) / segs
        val lit = (level * segs + 0.5f).toInt()
        for (i in 0 until segs) {
            paint.color = if (i < lit) color else off
            val bottom = height - i * (h + gap)
            c.drawRoundRect(0f, bottom - h, width.toFloat(), bottom, 2f, 2f, paint)
        }
    }
}

