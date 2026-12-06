package com.amuejunankar.ytdl

import android.content.Context
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.mapper.VideoInfo
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File

data class EngineState(
    val ready: Boolean = false,
    val message: String = "",
)

object Engine {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val _state = MutableStateFlow(EngineState(false, "Starting…"))
    val state: StateFlow<EngineState> = _state.asStateFlow()

    private var started = false

    fun init(context: Context) {
        if (started) return
        started = true
        val app = context.applicationContext
        scope.launch {
            runInit(app, allowRetry = true)
        }
    }

    private suspend fun runInit(app: Context, allowRetry: Boolean) {
        try {
            _state.value = EngineState(false, app.getString(R.string.engine_starting))
            YoutubeDL.getInstance().init(app)
            FFmpeg.getInstance().init(app)
            runCatching { YoutubeDL.getInstance().updateYoutubeDL(app) }
            _state.value = EngineState(true, app.getString(R.string.engine_ready))
        } catch (t: Throwable) {
            // The bundled Python runtime can fail to link on some devices/ROMs
            // when its extracted cache is stale or partial. Clear the cache and
            // retry once before reporting the failure.
            if (allowRetry) {
                clearCache(app)
                runInit(app, allowRetry = false)
                return
            }
            _state.value = EngineState(false, "Engine error: ${t.message}. Tap 'Reset downloader engine' in Settings.")
        }
    }

    fun reset(context: Context) {
        started = false
        clearCache(context.applicationContext)
        init(context)
    }

    private fun clearCache(app: Context) {
        runCatching { File(app.noBackupFilesDir, "youtubedl-android").deleteRecursively() }
        runCatching { File(app.filesDir, "youtubedl-android").deleteRecursively() }
    }

    fun fetchInfo(url: String): VideoInfo = YoutubeDL.getInstance().getInfo(url)
}