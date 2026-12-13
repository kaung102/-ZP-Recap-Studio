package com.zprecstudio

import androidx.activity.ComponentActivity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import android.text.InputType
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.setPadding
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID
import kotlin.concurrent.thread

class MainActivity : ComponentActivity() {
    private var videoUri: Uri? = null
    private var narrationUri: Uri? = null
    private var resultFile: File? = null
    private lateinit var videoStatus: TextView
    private lateinit var audioStatus: TextView
    private lateinit var status: TextView
    private lateinit var serverInput: EditText
    private lateinit var geminiKeyInput: EditText
    private lateinit var assemblyKeyInput: EditText
    private lateinit var runButton: Button
    private lateinit var progress: ProgressBar

    private val pickVideo = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            try { contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) {}
            videoUri = uri
            videoStatus.text = "ဗီဒီယို ရွေးပြီးပါပြီ"
            resultFile?.delete()
            resultFile = null
        }
    }
    private val pickAudio = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            try { contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) } catch (_: Exception) {}
            narrationUri = uri
            audioStatus.text = "မြန်မာဇာတ်ကြောင်းအသံ ရွေးပြီးပါပြီ"
        }
    }
    private val saveOutput = registerForActivityResult(ActivityResultContracts.CreateDocument("video/mp4")) { uri ->
        if (uri != null) {
            val file = resultFile
            if (file == null || !file.exists()) {
                Toast.makeText(this, "Output ဖိုင် မတွေ့ပါ", Toast.LENGTH_LONG).show()
            } else {
                thread {
                    try {
                        contentResolver.openOutputStream(uri)?.use { out -> file.inputStream().use { it.copyTo(out) } }
                        runOnUiThread { status.text = "MP4 သိမ်းဆည်းပြီးပါပြီ။ နောက်ဗီဒီယိုအသစ်ရွေးမှ ယခင် output ကို ဖယ်ရှားပါမည်။" }
                    } catch (e: Exception) {
                        runOnUiThread { status.text = "သိမ်းမရပါ: ${e.message}" }
                    }
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(24)
            gravity = Gravity.TOP
            setBackgroundColor(0xFFF7F5F0.toInt())
        }
        fun label(text: String, size: Float) = TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(0xFF211D1A.toInt())
        }
        root.addView(label("ZP Recap Studio", 27f))
        root.addView(label("တရုတ်ဇာတ်ကား + မြန်မာဇာတ်ကြောင်းအသံ", 15f))
        root.addView(label("Server HTTPS လိပ်စာ", 14f).apply { setPadding(0, 24, 0, 6) })
        serverInput = EditText(this).apply {
            setSingleLine(true)
            textSize = 14f
            setText("https://zp-recap-api.onrender.com")
            hint = "https://your-server.onrender.com"
        }
        root.addView(serverInput, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(label("Gemini API Key (AI အဓိပ္ပာယ်နားလည်ရန်)", 14f).apply { setPadding(0, 14, 0, 4) })
        geminiKeyInput = EditText(this).apply {
            setSingleLine(true)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            textSize = 14f
            hint = "Gemini API Key ထည့်ပါ"
        }
        root.addView(geminiKeyInput, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(label("AssemblyAI API Key (တရုတ်အသံမှ စာသားပြောင်းရန်)", 14f).apply { setPadding(0, 14, 0, 4) })
        assemblyKeyInput = EditText(this).apply {
            setSingleLine(true)
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            textSize = 14f
            hint = "AssemblyAI API Key ထည့်ပါ"
        }
        root.addView(assemblyKeyInput, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        root.addView(label("ဗီဒီယိုနှင့် အသံဖိုင်ကို ရွေးချယ်ပါ။", 16f).apply { setPadding(0, 20, 0, 10) })
        videoStatus = label("ဗီဒီယို မရွေးရသေးပါ", 14f)
        audioStatus = label("အသံ မရွေးရသေးပါ", 14f)
        root.addView(videoStatus)
        fun addButton(text: String, action: () -> Unit): Button {
            val b = Button(this).apply { this.text = text; setOnClickListener { action() } }
            root.addView(b, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = 8 })
            return b
        }
        addButton("တရုတ်ဗီဒီယိုရွေးရန် (MP4 / MOV / MKV)") { pickVideo.launch(arrayOf("video/*")) }
        runButton = addButton("တစ်ချက်နှိပ်ပြီး မြန်မာအသံ + Sync MP4 ထုတ်ရန်") { prepareChineseVideo() }
        progress = ProgressBar(this).apply { isIndeterminate = true; visibility = ProgressBar.GONE }
        root.addView(progress)
        status = label("ဗီဒီယိုတစ်ခုရွေးပြီး API Key နှစ်ခုထည့်ကာ စတင်နိုင်ပါပြီ။", 13f).apply { setPadding(0, 16, 0, 0) }
        root.addView(status)
        root.addView(label("တရုတ်အသံစာသားပြောင်းခြင်း၊ မြန်မာဇာတ်ကြောင်းရေးခြင်း၊ မြန်မာအသံထုတ်ခြင်း၊ Scene Matching နှင့် MP4 Export ကို အလိုအလျောက်လုပ်ဆောင်မည်။ API Key များကို request အတွက်သာ ပို့မည်။", 12f).apply { setPadding(0, 24, 0, 0) })
        setContentView(root)
    }


    private fun prepareChineseVideo() {
        val video = videoUri ?: run { Toast.makeText(this, "ဗီဒီယိုဖိုင်ကို အရင်ရွေးပါ", Toast.LENGTH_LONG).show(); return }
        val assemblyKey = assemblyKeyInput.text.toString().trim()
        val geminiKey = geminiKeyInput.text.toString().trim()
        if (assemblyKey.isBlank()) { status.text = "AssemblyAI API Key ထည့်ပါ"; return }
        if (geminiKey.isBlank()) { status.text = "Gemini API Key ထည့်ပါ"; return }
        val base = serverInput.text.toString().trim().trimEnd('/')
        if (!base.startsWith("https://")) { status.text = "HTTPS server လိပ်စာ မှန်ကန်စွာထည့်ပါ"; return }
        runButton.isEnabled = false
        progress.visibility = ProgressBar.VISIBLE
        status.text = "ဗီဒီယိုတင်နေသည်…"
        thread {
            try {
                val boundary = "----ZP" + UUID.randomUUID().toString().replace("-", "")
                val conn = (URL("$base/prepare").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"; connectTimeout = 30000; readTimeout = 180000
                    doOutput = true
                    setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                    setChunkedStreamingMode(1024 * 1024)
                }
                conn.outputStream.use { out ->
                    fun textField(name: String, value: String) {
                        out.write("--$boundary\r\n".toByteArray())
                        out.write("Content-Disposition: form-data; name=\"$name\"\r\n\r\n".toByteArray())
                        out.write(value.toByteArray(Charsets.UTF_8)); out.write("\r\n".toByteArray())
                    }
                    textField("assemblyai_api_key", assemblyKey)
                    textField("gemini_api_key", geminiKey)
                    out.write("--$boundary\r\n".toByteArray())
                    out.write("Content-Disposition: form-data; name=\"video\"; filename=\"movie.mp4\"\r\n".toByteArray())
                    out.write("Content-Type: video/mp4\r\n\r\n".toByteArray())
                    contentResolver.openInputStream(video)?.use { it.copyTo(out, 1024 * 1024) } ?: error("ဗီဒီယိုဖိုင်ဖတ်မရပါ")
                    out.write("\r\n--$boundary--\r\n".toByteArray()); out.flush()
                }
                val code = conn.responseCode
                val body = if (code in 200..299) conn.inputStream.bufferedReader().use { it.readText() } else conn.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $code"
                conn.disconnect()
                if (code !in 200..299) error(body.take(500))
                val jobId = org.json.JSONObject(body).getString("job_id")
                var finalScript: String? = null
                var tries = 0
                while (tries++ < 1800) {
                    Thread.sleep(3000)
                    val poll = (URL("$base/status/$jobId").openConnection() as HttpURLConnection).apply { connectTimeout = 15000; readTimeout = 30000 }
                    val pc = poll.responseCode
                    val pb = if (pc in 200..299) poll.inputStream.bufferedReader().use { it.readText() } else poll.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $pc"
                    poll.disconnect()
                    if (pc !in 200..299) error(pb.take(400))
                    val data = org.json.JSONObject(pb)
                    val phase = data.optString("status")
                    val msg = data.optString("message", "လုပ်ဆောင်နေသည်")
                    val pct = data.optInt("progress", 0)
                    runOnUiThread { status.text = "$msg ($pct%)" }
                    if (phase == "failed") error(msg)
                    if (phase == "script_ready") { finalScript = data.optString("script"); break }
                }
                val script = finalScript ?: error("လုပ်ငန်းစဉ် အချိန်ကျော်သွားပါသည်")
                runOnUiThread {
                    progress.visibility = ProgressBar.GONE
                    runButton.isEnabled = true
                    status.text = "ဇာတ်ကြောင်းစာသား ပြီးပါပြီ။ အသံနှင့် MP4 ကို ဆက်လက်ထုတ်နိုင်ပါပြီ။"
                    android.app.AlertDialog.Builder(this)
                        .setTitle("မြန်မာဇာတ်ကြောင်းစာသား")
                        .setMessage(script)
                        .setPositiveButton("အသံထုတ် + MP4") { _, _ ->
                            android.app.AlertDialog.Builder(this)
                                .setTitle("မြန်မာ Narrator အသံရွေးပါ")
                                .setItems(arrayOf("Thiha — အမျိုးသားအသံ", "Nilar — အမျိုးသမီးအသံ")) { _, which ->
                                    val voice = if (which == 0) "my-MM-ThihaNeural" else "my-MM-NilarNeural"
                                    finishRecap(jobId, script, voice)
                                }.show()
                        }
                        .setNeutralButton("စာသားကူးရန်") { _, _ ->
                            val clip = getSystemService(android.content.ClipboardManager::class.java)
                            clip.setPrimaryClip(android.content.ClipData.newPlainText("ZP Recap Script", script))
                            Toast.makeText(this, "စာသားကူးယူပြီးပါပြီ", Toast.LENGTH_SHORT).show()
                        }
                        .setNegativeButton("နောက်မှ", null).show()
                }
            } catch (e: Exception) {
                runOnUiThread { status.text = "မအောင်မြင်ပါ: ${e.message}"; progress.visibility = ProgressBar.GONE; runButton.isEnabled = true }
            }
        }
    }


    private fun finishRecap(jobId: String, script: String, voice: String) {
        val base = serverInput.text.toString().trim().trimEnd('/')
        val geminiKey = geminiKeyInput.text.toString().trim()
        runButton.isEnabled = false
        progress.visibility = ProgressBar.VISIBLE
        status.text = "မြန်မာအသံထုတ်လုပ်နေသည်…"
        thread {
            try {
                val boundary = "----ZP" + UUID.randomUUID().toString().replace("-", "")
                val conn = (URL("$base/finish").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"; connectTimeout = 30000; readTimeout = 180000
                    doOutput = true
                    setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                }
                conn.outputStream.use { out ->
                    fun field(name: String, value: String) {
                        out.write("--$boundary\\r\\n".toByteArray())
                        out.write("Content-Disposition: form-data; name=\\"$name\\"\\r\\n\\r\\n".toByteArray())
                        out.write(value.toByteArray(Charsets.UTF_8)); out.write("\\r\\n".toByteArray())
                    }
                    field("job_id", jobId)
                    field("script", script)
                    field("voice", voice)
                    field("gemini_api_key", geminiKey)
                    out.write("--$boundary--\\r\\n".toByteArray())
                }
                val code = conn.responseCode
                val body = if (code in 200..299) conn.inputStream.bufferedReader().use { it.readText() }
                    else conn.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $code"
                conn.disconnect()
                if (code !in 200..299) error(body.take(600))
                var completed = false
                var attempts = 0
                while (!completed && attempts++ < 1800) {
                    Thread.sleep(3000)
                    val poll = (URL("$base/status/$jobId").openConnection() as HttpURLConnection).apply {
                        connectTimeout = 15000; readTimeout = 30000
                    }
                    val pc = poll.responseCode
                    val pb = if (pc in 200..299) poll.inputStream.bufferedReader().use { it.readText() }
                        else poll.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $pc"
                    poll.disconnect()
                    if (pc !in 200..299) error(pb.take(500))
                    val data = org.json.JSONObject(pb)
                    val phase = data.optString("status")
                    val pct = data.optInt("progress", 0)
                    val msg = data.optString("message", "လုပ်ဆောင်နေသည်")
                    runOnUiThread { status.text = "$msg ($pct%)" }
                    if (phase == "failed") error(msg)
                    if (phase == "complete") completed = true
                }
                if (!completed) error("လုပ်ငန်းစဉ် အချိန်ကျော်သွားပါသည်")
                runOnUiThread { status.text = "MP4 ကို ဖုန်းထဲသိမ်းရန် ပြင်ဆင်နေသည်…" }
                val dl = (URL("$base/download/$jobId").openConnection() as HttpURLConnection).apply {
                    connectTimeout = 15000; readTimeout = 7200000
                }
                if (dl.responseCode !in 200..299) error(dl.errorStream?.bufferedReader()?.use { it.readText() } ?: "Download failed")
                val file = File(cacheDir, "zp-recap-result.mp4")
                dl.inputStream.use { input -> file.outputStream().use { input.copyTo(it, 1024 * 1024) } }
                dl.disconnect()
                resultFile = file
                runOnUiThread {
                    progress.visibility = ProgressBar.GONE
                    runButton.isEnabled = true
                    status.text = "မြန်မာအသံ + AI Scene Matching + MP4 Export ပြီးပါပြီ။"
                    addSaveButton()
                }
            } catch (e: Exception) {
                runOnUiThread {
                    progress.visibility = ProgressBar.GONE
                    runButton.isEnabled = true
                    status.text = "မအောင်မြင်ပါ: ${e.message}"
                }
            }
        }
    }

    private fun startProcessing() {
        val video = videoUri ?: run { Toast.makeText(this, "ဗီဒီယိုဖိုင်ကို အရင်ရွေးပါ", Toast.LENGTH_LONG).show(); return }
        val audio = narrationUri ?: run { Toast.makeText(this, "မြန်မာအသံဖိုင်ကို အရင်ရွေးပါ", Toast.LENGTH_LONG).show(); return }
        val apiKey = geminiKeyInput.text.toString().trim()
        if (apiKey.isBlank()) { status.text = "Gemini API Key ထည့်ပါ"; return }
        val base = serverInput.text.toString().trim().trimEnd('/')
        if (!base.startsWith("https://")) { status.text = "HTTPS server လိပ်စာ မှန်ကန်စွာထည့်ပါ"; return }
        runButton.isEnabled = false
        progress.visibility = ProgressBar.VISIBLE
        status.text = "ဗီဒီယိုနဲ့ အသံကို server သို့ ပို့နေသည်…"
        thread {
            try {
                val boundary = "----ZP" + UUID.randomUUID().toString().replace("-", "")
                val conn = (URL("$base/process").openConnection() as HttpURLConnection).apply {
                    requestMethod = "POST"
                    connectTimeout = 30000
                    readTimeout = 180000
                    doOutput = true
                    setRequestProperty("Content-Type", "multipart/form-data; boundary=$boundary")
                    setChunkedStreamingMode(1024 * 1024)
                }
                conn.outputStream.use { out ->
                    out.write("--$boundary\r\n".toByteArray())
                    out.write("Content-Disposition: form-data; name=\"gemini_api_key\"\r\n\r\n".toByteArray())
                    out.write(apiKey.toByteArray(Charsets.UTF_8))
                    out.write("\r\n".toByteArray())
                    fun field(name: String, filename: String, mime: String, uri: Uri) {
                        out.write("--$boundary\r\n".toByteArray())
                        out.write("Content-Disposition: form-data; name=\"$name\"; filename=\"$filename\"\r\n".toByteArray())
                        out.write("Content-Type: $mime\r\n\r\n".toByteArray())
                        contentResolver.openInputStream(uri)?.use { input -> input.copyTo(out, 1024 * 1024) }
                            ?: throw IllegalStateException("ဖိုင်ဖတ်မရပါ")
                        out.write("\r\n".toByteArray())
                    }
                    field("video", "movie.mp4", "video/mp4", video)
                    field("narration", "narration.mp3", "audio/mpeg", audio)
                    out.write("--$boundary--\r\n".toByteArray())
                    out.flush()
                }
                val code = conn.responseCode
                val responseText = if (code in 200..299) conn.inputStream.bufferedReader().use { it.readText() }
                    else conn.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $code"
                conn.disconnect()
                if (code !in 200..299) throw IllegalStateException(responseText.take(700))
                val jobId = org.json.JSONObject(responseText).getString("job_id")
                var completed = false
                var attempts = 0
                while (!completed && attempts < 1800) {
                    Thread.sleep(3000)
                    attempts++
                    val poll = (URL("$base/status/$jobId").openConnection() as HttpURLConnection).apply {
                        connectTimeout = 15000
                        readTimeout = 30000
                    }
                    val pollCode = poll.responseCode
                    val pollText = if (pollCode in 200..299) poll.inputStream.bufferedReader().use { it.readText() }
                        else poll.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $pollCode"
                    poll.disconnect()
                    if (pollCode !in 200..299) throw IllegalStateException(pollText.take(500))
                    val data = org.json.JSONObject(pollText)
                    val phase = data.optString("status")
                    val percent = data.optInt("progress", 0)
                    val message = data.optString("message", "လုပ်ဆောင်နေသည်")
                    runOnUiThread { status.text = "$message ($percent%)" }
                    if (phase == "failed") throw IllegalStateException(message)
                    if (phase == "complete") completed = true
                }
                if (!completed) throw IllegalStateException("လုပ်ငန်းစဉ်အချိန်ကျော်သွားပါသည်")
                runOnUiThread { status.text = "MP4 ကို download လုပ်နေသည်…" }
                val dl = (URL("$base/download/$jobId").openConnection() as HttpURLConnection).apply {
                    connectTimeout = 15000
                    readTimeout = 7200000
                }
                if (dl.responseCode !in 200..299) throw IllegalStateException(dl.errorStream?.bufferedReader()?.use { it.readText() } ?: "Download failed")
                val file = File(cacheDir, "zp-recap-result.mp4")
                dl.inputStream.use { input -> file.outputStream().use { input.copyTo(it, 1024 * 1024) } }
                dl.disconnect()
                resultFile = file
                runOnUiThread {
                    progress.visibility = ProgressBar.GONE
                    runButton.isEnabled = true
                    status.text = "MP4 ပြီးပါပြီ။ Save MP4 ကိုနှိပ်ပြီး ဖုန်းထဲသိမ်းပါ။"
                    addSaveButton()
                }
            } catch (e: Exception) {
                runOnUiThread {
                    progress.visibility = ProgressBar.GONE
                    runButton.isEnabled = true
                    status.text = "မအောင်မြင်ပါ: ${e.message}"
                }
            }
        }
    }

    private fun addSaveButton() {
        val b = Button(this).apply {
            text = "MP4 သိမ်းရန်"
            setOnClickListener { saveOutput.launch("ZP-Recap-Synced.mp4") }
        }
        (status.parent as? LinearLayout)?.addView(b)
    }
}
