package com.amuejunankar.ytdl

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

data class HistoryEntry(
    val title: String,
    val meta: String,
    val date: String,
    val folder: String,
)

/**
 * Finished downloads, newest first, kept in SharedPreferences as JSON.
 *
 * Only a short summary is stored - never a file path the app cannot reopen -
 * so the list stays small and can be cleared without touching saved media.
 */
class HistoryStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("download_history", Context.MODE_PRIVATE)

    fun items(): List<HistoryEntry> {
        val raw = prefs.getString(KEY, null) ?: return emptyList()
        return runCatching {
            val array = JSONArray(raw)
            (0 until array.length()).mapNotNull { index ->
                val obj = array.optJSONObject(index) ?: return@mapNotNull null
                HistoryEntry(
                    title = obj.optString("title"),
                    meta = obj.optString("meta"),
                    date = obj.optString("date"),
                    folder = obj.optString("folder"),
                )
            }
        }.getOrDefault(emptyList())
    }

    fun add(title: String, meta: String, folder: String) {
        val entry = JSONObject().apply {
            put("title", title.ifBlank { "Video" })
            put("meta", meta)
            put("date", SimpleDateFormat("MMM dd, yyyy · hh:mm a", Locale.US).format(Date()))
            put("folder", folder)
        }
        val list = mutableListOf(entry)
        items().forEach { item ->
            list += JSONObject().apply {
                put("title", item.title)
                put("meta", item.meta)
                put("date", item.date)
                put("folder", item.folder)
            }
        }
        val trimmed = if (list.size > MAX_ITEMS) list.subList(0, MAX_ITEMS) else list
        prefs.edit().putString(KEY, JSONArray(trimmed).toString()).apply()
    }

    fun clear() {
        prefs.edit().remove(KEY).apply()
    }

    private companion object {
        const val KEY = "entries"
        const val MAX_ITEMS = 120
    }
}
