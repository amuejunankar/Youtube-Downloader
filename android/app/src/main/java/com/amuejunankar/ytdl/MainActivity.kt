package com.amuejunankar.ytdl

import android.Manifest
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.widget.ArrayAdapter
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.content.ContextCompat
import androidx.core.view.ViewCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.amuejunankar.ytdl.databinding.ActivityMainBinding
import com.amuejunankar.ytdl.databinding.ItemHistoryBinding
import com.amuejunankar.ytdl.databinding.ItemRecentBinding
import com.google.android.material.button.MaterialButtonToggleGroup
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.net.HttpURLConnection
import java.net.URL
import java.util.Locale

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var historyStore: HistoryStore
    private val prefs by lazy { getSharedPreferences("settings", Context.MODE_PRIVATE) }

    private val qualities: List<Pair<String, String>> = listOf(
        "Best available" to "bv*+ba/b",
        "2160p" to "bv*[height<=2160]+ba/b[height<=2160]/b",
        "1440p" to "bv*[height<=1440]+ba/b[height<=1440]/b",
        "1080p" to "bv*[height<=1080]+ba/b[height<=1080]/b",
        "720p" to "bv*[height<=720]+ba/b[height<=720]/b",
        "480p" to "bv*[height<=480]+ba/b[height<=480]/b",
        "360p" to "bv*[height<=360]+ba/b[height<=360]/b",
    )
    private val formats = listOf("MP4", "MP3")

    private var engineReady = false
    private var busy = false
    private var analyzing = false
    private var pendingDownload = false
    private var pendingUrl: String? = null
    private var analyzedUrl: String? = null
    private var recordedFor: String? = null

    private var currentPage = PAGE_HOME
    private var navSyncing = false
    private var filter = FILTER_ALL

    private var currentQualityLabel = "1080p"
    private var currentAudio = false

    private val notificationPermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    private val storagePermission =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
            if (granted) startDownload() else toast(getString(R.string.storage_needed))
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)
        historyStore = HistoryStore(this)

        applyEdgeToEdge()
        setupDropdowns()
        setupActions()
        setupNavigation()
        setupSettings()
        setupFilters()
        observeEngine()
        observeDownloads()
        requestNotificationPermissionIfNeeded()
        handleIntent(intent)
        renderHistory()
        renderRecent()
        showPage(PAGE_HOME, animate = false)
        if (savedInstanceState == null) animateEntrance()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun applyEdgeToEdge() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        ViewCompat.setOnApplyWindowInsetsListener(binding.root) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars())
            view.setPadding(bars.left, 0, bars.right, 0)
            binding.pageHost.setPadding(0, bars.top, 0, 0)
            insets
        }
        val night = resources.configuration.uiMode and
            Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
        WindowInsetsControllerCompat(window, binding.root).isAppearanceLightStatusBars = !night
    }

    // ------------------------------------------------------------------ //
    // Setup
    // ------------------------------------------------------------------ //

    private fun setupDropdowns() {
        val qualityAdapter = ArrayAdapter(
            this, android.R.layout.simple_list_item_1, qualities.map { it.first },
        )
        binding.qualityInput.setAdapter(qualityAdapter)
        binding.settingsQuality.setAdapter(qualityAdapter)

        val savedQuality = prefs.getString("quality", "1080p") ?: "1080p"
        val qualityLabel = if (qualities.any { it.first == savedQuality }) savedQuality else "1080p"
        binding.qualityInput.setText(qualityLabel, false)
        binding.settingsQuality.setText(qualityLabel, false)

        val formatAdapter = ArrayAdapter(
            this, android.R.layout.simple_list_item_1, formats,
        )
        binding.formatInput.setAdapter(formatAdapter)
        binding.settingsFormat.setAdapter(formatAdapter)
        val savedFormat = prefs.getString("format", "MP4") ?: "MP4"
        binding.formatInput.setText(savedFormat, false)
        binding.settingsFormat.setText(savedFormat, false)

        binding.formatInput.setOnItemClickListener { _, _, _, _ ->
            prefs.edit().putString("format", binding.formatInput.text.toString()).apply()
            binding.settingsFormat.setText(binding.formatInput.text.toString(), false)
        }
        listOf(
            binding.formatInput,
            binding.qualityInput,
            binding.settingsFormat,
            binding.settingsQuality,
        ).forEach { field ->
            field.setOnClickListener { field.showDropDown() }
            field.setOnFocusChangeListener { _, hasFocus -> if (hasFocus) field.showDropDown() }
        }
        binding.qualityInput.setOnItemClickListener { _, _, _, _ ->
            prefs.edit().putString("quality", binding.qualityInput.text.toString()).apply()
            binding.settingsQuality.setText(binding.qualityInput.text.toString(), false)
        }
        binding.settingsFormat.setOnItemClickListener { _, _, _, _ ->
            prefs.edit().putString("format", binding.settingsFormat.text.toString()).apply()
            binding.formatInput.setText(binding.settingsFormat.text.toString(), false)
        }
        binding.settingsQuality.setOnItemClickListener { _, _, _, _ ->
            prefs.edit().putString("quality", binding.settingsQuality.text.toString()).apply()
            binding.qualityInput.setText(binding.settingsQuality.text.toString(), false)
        }

        binding.autoAnalyzeSwitch.isChecked = prefs.getBoolean("autoAnalyze", true)
        binding.autoAnalyzeSwitch.setOnCheckedChangeListener { _, checked ->
            prefs.edit().putBoolean("autoAnalyze", checked).apply()
        }
        binding.versionValue.text = versionName()
        binding.legalNote.text = getString(R.string.legal_note)
        binding.resetEngineButton.setOnClickListener {
            Engine.reset(this)
            toast(getString(R.string.engine_starting))
        }
    }

    private fun versionName(): String = runCatching {
        packageManager.getPackageInfo(packageName, 0).versionName ?: ""
    }.getOrDefault("")

    private fun setupActions() {
        binding.urlLayout.setEndIconOnClickListener { pasteFromClipboard() }
        binding.downloadButton.setOnClickListener { beginDownload() }
        binding.cancelButton.setOnClickListener { DownloadService.cancel(this) }
        binding.seeAll.setOnClickListener { showPage(PAGE_HISTORY) }
        binding.clearAll.setOnClickListener {
            if (historyStore.items().isEmpty()) {
                toast(getString(R.string.history_empty))
            } else {
                historyStore.clear()
                renderHistory()
                renderRecent()
                toast(getString(R.string.clear_all))
            }
        }
    }

    private fun setupFilters() {
        binding.filterChips.setOnCheckedStateChangeListener { _, checkedIds ->
            filter = when (checkedIds.firstOrNull()) {
                R.id.chipDownloading -> FILTER_DOWNLOADING
                R.id.chipCompleted -> FILTER_COMPLETED
                else -> FILTER_ALL
            }
            renderHistory()
        }
    }

    private fun setupNavigation() {
        binding.bottomNav.setOnItemSelectedListener { item ->
            if (!navSyncing) {
                val page = when (item.itemId) {
                    R.id.nav_downloads -> PAGE_DOWNLOADS
                    R.id.nav_history -> PAGE_HISTORY
                    R.id.nav_settings -> PAGE_SETTINGS
                    else -> PAGE_HOME
                }
                showPage(page)
            }
            true
        }
    }

    private fun setupSettings() {
        val mode = prefs.getString("theme", "system") ?: "system"
        val checked = when (mode) {
            "light" -> R.id.themeLight
            "dark" -> R.id.themeDark
            else -> R.id.themeSystem
        }
        binding.themeGroup.check(checked)
        binding.themeGroup.addOnButtonCheckedListener { _: MaterialButtonToggleGroup, id: Int, isChecked: Boolean ->
            if (!isChecked) return@addOnButtonCheckedListener
            val value = when (id) {
                R.id.themeLight -> "light"
                R.id.themeDark -> "dark"
                else -> "system"
            }
            prefs.edit().putString("theme", value).apply()
            AppCompatDelegate.setDefaultNightMode(
                when (value) {
                    "light" -> AppCompatDelegate.MODE_NIGHT_NO
                    "dark" -> AppCompatDelegate.MODE_NIGHT_YES
                    else -> AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
                },
            )
        }
    }

    private fun showPage(page: Int, animate: Boolean = true) {
        val pages = listOf(
            binding.homePage,
            binding.downloadsPage,
            binding.historyPage,
            binding.settingsPage,
        )
        if (page == currentPage && pages[page].visibility == View.VISIBLE) {
            syncNav(page)
            return
        }
        pages.forEachIndexed { index, view ->
            view.visibility = if (index == page) View.VISIBLE else View.GONE
        }
        currentPage = page
        syncNav(page)
        if (page == PAGE_DOWNLOADS || page == PAGE_HISTORY) renderHistory()
        renderRecent()
        if (animate) {
            val target = pages[page]
            val lift = 14f * resources.displayMetrics.density
            target.alpha = 0f
            target.translationY = lift
            target.animate()
                .alpha(1f)
                .translationY(0f)
                .setDuration(230L)
                .setInterpolator(DecelerateInterpolator())
                .start()
        }
    }

    private fun syncNav(page: Int) {
        val id = when (page) {
            PAGE_DOWNLOADS -> R.id.nav_downloads
            PAGE_HISTORY -> R.id.nav_history
            PAGE_SETTINGS -> R.id.nav_settings
            else -> R.id.nav_home
        }
        if (binding.bottomNav.selectedItemId != id) {
            navSyncing = true
            binding.bottomNav.selectedItemId = id
            navSyncing = false
        }
    }

    private fun animateEntrance() {
        val sections = listOf(
            binding.heroCard,
            binding.formatInput.parent.parent as View,
            binding.playlistSwitch,
            binding.engineStatus,
        )
        val lift = 22f * resources.displayMetrics.density
        sections.forEachIndexed { index, view ->
            view.alpha = 0f
            view.translationY = lift
            view.animate()
                .alpha(1f)
                .translationY(0f)
                .setStartDelay(40L + index * 60L)
                .setDuration(380L)
                .setInterpolator(DecelerateInterpolator())
                .start()
        }
    }

    // ------------------------------------------------------------------ //
    // Link handling
    // ------------------------------------------------------------------ //

    private fun pasteFromClipboard() {
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
        val text = clipboard.primaryClip?.getItemAt(0)?.coerceToText(this)?.toString()
        if (text.isNullOrBlank()) {
            toast(getString(R.string.paste_empty))
        } else {
            binding.urlInput.setText(text.trim())
            if (prefs.getBoolean("autoAnalyze", true)) analyze() else toast(getString(R.string.idle))
        }
    }

    private fun beginDownload() {
        val url = binding.urlInput.text?.toString()?.trim().orEmpty()
        if (url.isEmpty()) {
            toast(getString(R.string.paste_empty))
            return
        }
        if (!engineReady) {
            toast(getString(R.string.engine_starting))
            return
        }
        if (analyzedUrl != url || binding.titleText.text.isNullOrBlank()) {
            pendingDownload = true
            analyze()
        } else {
            startDownload()
        }
    }

    private fun analyze() {
        if (analyzing) return
        if (!engineReady) {
            toast(getString(R.string.engine_starting))
            return
        }
        val url = binding.urlInput.text?.toString()?.trim().orEmpty()
        if (url.isEmpty()) {
            toast(getString(R.string.paste_empty))
            return
        }

        analyzing = true
        binding.downloadButton.isEnabled = false
        binding.engineStatus.text = getString(R.string.analyzing)

        lifecycleScope.launch {
            val result = withContext(Dispatchers.IO) { runCatching { Engine.fetchInfo(url) } }
            analyzing = false
            binding.downloadButton.isEnabled = engineReady

            result.onSuccess { info ->
                revealVideoCard()
                binding.titleText.text = info.title ?: info.fulltitle ?: ""
                val duration = formatDuration(info.duration)
                val uploader = info.uploader ?: ""
                binding.metaText.text = listOf(uploader, duration)
                    .filter { it.isNotBlank() }
                    .joinToString("  ·  ")
                binding.engineStatus.text = getString(R.string.video_ready)
                analyzedUrl = url
                loadThumbnail(info.thumbnail)
                if (pendingDownload) {
                    pendingDownload = false
                    startDownload()
                }
            }.onFailure { error ->
                pendingDownload = false
                hideVideoCard()
                binding.engineStatus.text =
                    getString(R.string.analysis_failed) + ": " + (error.message ?: "")
            }
        }
    }

    private fun startDownload() {
        if (busy) return
        if (!engineReady) {
            toast(getString(R.string.engine_starting))
            return
        }
        val url = binding.urlInput.text?.toString()?.trim().orEmpty()
        if (url.isEmpty()) {
            toast(getString(R.string.paste_empty))
            return
        }
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.WRITE_EXTERNAL_STORAGE,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                storagePermission.launch(Manifest.permission.WRITE_EXTERNAL_STORAGE)
                return
            }
        }

        val label = binding.qualityInput.text?.toString().orEmpty()
        val format = qualities.firstOrNull { it.first == label }?.second ?: "bv*+ba/b"
        currentQualityLabel = label.ifBlank { "Best available" }
        currentAudio = binding.formatInput.text?.toString() == "MP3"

        DownloadService.start(
            this,
            url,
            format,
            currentAudio,
            binding.playlistSwitch.isChecked,
        )

        binding.currentTitle.text = binding.titleText.text?.takeIf { it.isNotBlank() } ?: url
        binding.currentPercent.text = "0%"
        binding.currentStatus.text = getString(R.string.downloading)
        binding.currentProgress.isIndeterminate = true
        showCurrentCard(true)
        showPage(PAGE_DOWNLOADS)
    }

    private fun showCurrentCard(show: Boolean) {
        val card = binding.currentCard
        if (show) {
            if (card.visibility != View.VISIBLE) {
                card.visibility = View.VISIBLE
                card.alpha = 0f
            }
            card.animate().alpha(1f).setDuration(220L).start()
        } else {
            card.animate().alpha(0f).setDuration(160L).withEndAction {
                card.visibility = View.GONE
                card.alpha = 1f
            }.start()
        }
    }

    private fun handleIntent(intent: Intent?) {
        val url = extractUrl(intent) ?: return
        binding.urlInput.setText(url)
        pendingUrl = url
        maybeAutoAnalyze()
    }

    private fun extractUrl(intent: Intent?): String? {
        if (intent == null) return null
        val raw = when (intent.action) {
            Intent.ACTION_VIEW -> intent.data?.toString()
            Intent.ACTION_SEND -> intent.getStringExtra(Intent.EXTRA_TEXT)
            else -> null
        } ?: return null
        return Regex("https?://\\S+").find(raw)?.value?.trimEnd('.', ',', ')', '"', '\'')
    }

    private fun maybeAutoAnalyze() {
        if (!engineReady) return
        val url = pendingUrl ?: return
        if (binding.urlInput.text?.toString() != url) return
        pendingUrl = null
        analyze()
    }

    private fun loadThumbnail(url: String?) {
        if (url.isNullOrBlank()) {
            binding.thumbnail.setImageDrawable(null)
            return
        }
        lifecycleScope.launch {
            val bitmap = withContext(Dispatchers.IO) { downloadBitmap(url) }
            if (bitmap != null) {
                binding.thumbnail.alpha = 0f
                binding.thumbnail.setImageBitmap(bitmap)
                binding.thumbnail.animate().alpha(1f).setDuration(220L).start()
            }
        }
    }

    private fun downloadBitmap(url: String): Bitmap? = try {
        val connection = (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000
            readTimeout = 15_000
            instanceFollowRedirects = true
        }
        connection.inputStream.use { BitmapFactory.decodeStream(it) }
    } catch (t: Throwable) {
        null
    }

    // ------------------------------------------------------------------ //
    // Lists
    // ------------------------------------------------------------------ //

    private fun renderHistory() {
        val entries = historyStore.items()
        val downloads = binding.downloadsList
        val history = binding.historyList
        downloads.removeAllViews()
        history.removeAllViews()

        val visible = when (filter) {
            FILTER_COMPLETED -> entries
            FILTER_DOWNLOADING -> emptyList()
            else -> entries
        }
        entries.forEachIndexed { index, entry ->
            history.addView(historyRow(entry, index))
        }
        visible.forEachIndexed { index, entry ->
            downloads.addView(historyRow(entry, index))
        }
        binding.historyEmpty.visibility = if (entries.isEmpty()) View.VISIBLE else View.GONE
        binding.downloadsEmpty.visibility = if (visible.isEmpty()) View.VISIBLE else View.GONE
    }

    private fun historyRow(entry: HistoryEntry, index: Int): View {
        val row = ItemHistoryBinding.inflate(LayoutInflater.from(this))
        row.rowTitle.text = entry.title
        row.rowMeta.text = entry.meta
        row.rowDate.text = entry.date
        row.rowStatus.text = getString(R.string.filter_completed)
        row.rowOpen.setOnClickListener { toast(entry.folder) }
        row.root.setOnClickListener { toast(entry.folder) }
        val lift = 12f * resources.displayMetrics.density
        row.root.alpha = 0f
        row.root.translationY = lift
        row.root.animate()
            .alpha(1f)
            .translationY(0f)
            .setStartDelay(index.coerceAtMost(6) * 45L)
            .setDuration(280L)
            .setInterpolator(DecelerateInterpolator())
            .start()
        return row.root
    }

    private fun renderRecent() {
        val list = binding.recentList
        list.removeAllViews()
        val entries = historyStore.items().take(3)
        binding.recentEmpty.visibility = if (entries.isEmpty()) View.VISIBLE else View.GONE
        entries.forEachIndexed { index, entry ->
            val row = ItemRecentBinding.inflate(LayoutInflater.from(this))
            row.recentTitle.text = entry.title
            row.recentMeta.text = entry.meta
            row.root.setOnClickListener { showPage(PAGE_HISTORY) }
            row.root.alpha = 0f
            row.root.animate().alpha(1f).setStartDelay(index * 60L).setDuration(260L).start()
            list.addView(row.root)
        }
    }

    // ------------------------------------------------------------------ //
    // State observers
    // ------------------------------------------------------------------ //

    private fun observeEngine() {
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                Engine.state.collect { state ->
                    engineReady = state.ready
                    binding.engineStatus.text = state.message
                    binding.downloadButton.isEnabled = state.ready && !analyzing
                    if (state.ready) maybeAutoAnalyze()
                }
            }
        }
    }

    private fun observeDownloads() {
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.STARTED) {
                DownloadBus.status.collect { status ->
                    val wasBusy = busy
                    busy = status.running && !status.finished && status.error == null
                    binding.cancelButton.isEnabled = busy
                    binding.downloadButton.isEnabled = !busy && engineReady

                    when {
                        status.error != null -> {
                            binding.currentProgress.isIndeterminate = false
                            binding.currentProgress.setProgressCompat(0, true)
                            binding.currentPercent.text = ""
                            binding.currentStatus.text =
                                getString(R.string.failed) + ": " + status.error
                            showCurrentCard(true)
                        }
                        status.finished -> {
                            binding.currentProgress.isIndeterminate = false
                            binding.currentProgress.setProgressCompat(100, true)
                            binding.currentPercent.text = "100%"
                            binding.currentStatus.text = status.message
                            showCurrentCard(true)
                            if (wasBusy || busy) recordFinished(status.result ?: status.message)
                        }
                        status.running -> {
                            recordedFor = null
                            showCurrentCard(true)
                            if (status.progress >= 0f) {
                                binding.currentProgress.isIndeterminate = false
                                binding.currentProgress.setProgressCompat(
                                    status.progress.toInt().coerceIn(0, 100),
                                    true,
                                )
                                binding.currentPercent.text = "${status.progress.toInt()}%"
                            } else {
                                binding.currentProgress.isIndeterminate = true
                                binding.currentPercent.text = ""
                            }
                            val eta = if (status.etaSeconds > 0) {
                                "  ETA " + formatDuration(status.etaSeconds.toInt())
                            } else {
                                ""
                            }
                            binding.currentStatus.text = (status.message + eta).trim()
                        }
                        else -> {
                            if (status.message.isNotBlank()) binding.currentStatus.text = status.message
                        }
                    }
                }
            }
        }
    }

    private fun recordFinished(folder: String) {
        if (recordedFor == folder + currentQualityLabel) return
        recordedFor = folder + currentQualityLabel
        val title = binding.titleText.text?.toString()?.takeIf { it.isNotBlank() }
            ?: binding.urlInput.text?.toString().orEmpty()
        val quality = if (currentAudio) "MP3 · 320 kbps" else "MP4 · $currentQualityLabel"
        historyStore.add(title, quality, folder)
        renderHistory()
        renderRecent()
    }

    private fun requestNotificationPermissionIfNeeded() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    // ------------------------------------------------------------------ //
    // Animations and helpers
    // ------------------------------------------------------------------ //

    private fun revealVideoCard() {
        val card = binding.videoCard
        if (card.visibility != View.VISIBLE) {
            card.visibility = View.VISIBLE
            card.alpha = 0f
            card.translationY = 12f * resources.displayMetrics.density
            card.scaleX = 0.98f
            card.scaleY = 0.98f
        }
        card.animate()
            .alpha(1f)
            .translationY(0f)
            .scaleX(1f)
            .scaleY(1f)
            .setDuration(260L)
            .setInterpolator(DecelerateInterpolator())
            .start()
    }

    private fun hideVideoCard() {
        val card = binding.videoCard
        if (card.visibility != View.VISIBLE) return
        card.animate()
            .alpha(0f)
            .translationY(-8f * resources.displayMetrics.density)
            .setDuration(170L)
            .withEndAction {
                card.visibility = View.GONE
                card.alpha = 1f
                card.translationY = 0f
            }
            .start()
    }

    private fun formatDuration(totalSeconds: Int): String {
        if (totalSeconds <= 0) return ""
        val hours = totalSeconds / 3600
        val minutes = (totalSeconds % 3600) / 60
        val seconds = totalSeconds % 60
        return if (hours > 0) {
            String.format(Locale.US, "%d:%02d:%02d", hours, minutes, seconds)
        } else {
            String.format(Locale.US, "%d:%02d", minutes, seconds)
        }
    }

    private fun toast(message: String) {
        Toast.makeText(this, message, Toast.LENGTH_SHORT).show()
    }

    private companion object {
        const val PAGE_HOME = 0
        const val PAGE_DOWNLOADS = 1
        const val PAGE_HISTORY = 2
        const val PAGE_SETTINGS = 3

        const val FILTER_ALL = 0
        const val FILTER_DOWNLOADING = 1
        const val FILTER_COMPLETED = 2
    }
}
