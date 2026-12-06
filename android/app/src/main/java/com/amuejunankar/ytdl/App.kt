package com.amuejunankar.ytdl

import android.app.Application
import androidx.appcompat.app.AppCompatDelegate

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        applySavedTheme()
        Engine.init(this)
    }

    /** Restore the saved Light / Dark / System choice before any activity appears. */
    private fun applySavedTheme() {
        val mode = getSharedPreferences("settings", MODE_PRIVATE)
            .getString("theme", "system") ?: "system"
        AppCompatDelegate.setDefaultNightMode(
            when (mode) {
                "light" -> AppCompatDelegate.MODE_NIGHT_NO
                "dark" -> AppCompatDelegate.MODE_NIGHT_YES
                else -> AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM
            },
        )
    }
}
