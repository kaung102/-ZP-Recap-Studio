package com.zprecstudio

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.view.setPadding

class MainActivity : Activity() {
    private var videoUri: Uri? = null
    private var narrationUri: Uri? = null
    private lateinit var videoStatus: TextView
    private lateinit var audioStatus: TextView

    private val pickVideo = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            videoUri = uri
            videoStatus.text = "ဗီဒီယို ရွေးပြီးပါပြီ"
        }
    }
    private val pickAudio = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) {
            contentResolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION)
            narrationUri = uri
            audioStatus.text = "မြန်မာဇာတ်ကြောင်းအသံ ရွေးပြီးပါပြီ"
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
        fun title(text: String, size: Float) = TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(0xFF211D1A.toInt())
        }
        root.addView(title("ZP Recap Studio", 27f))
        root.addView(title("တရုတ်ဇာတ်ကား + မြန်မာဇာတ်ကြောင်းအသံ", 15f))
        root.addView(title("ဗီဒီယိုနှင့် အသံဖိုင်ကို ရွေးချယ်ပါ။", 16f).apply {
            setPadding(0, 28, 0, 12)
        })
        videoStatus = title("ဗီဒီယို မရွေးရသေးပါ", 14f)
        audioStatus = title("အသံ မရွေးရသေးပါ", 14f)
        fun addButton(label: String, action: () -> Unit) {
            root.addView(Button(this).apply {
                text = label
                setOnClickListener { action() }
            }, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = 12
            })
        }
        root.addView(videoStatus)
        addButton("ဗီဒီယိုရွေးရန် (MP4)") { pickVideo.launch(arrayOf("video/*")) }
        root.addView(audioStatus.apply { setPadding(0, 18, 0, 0) })
        addButton("မြန်မာအသံရွေးရန် (MP3 / WAV)") { pickAudio.launch(arrayOf("audio/*")) }
        addButton("Sync လုပ်ရန်") {
            val missing = when {
                videoUri == null -> "ဗီဒီယိုဖိုင်ကို အရင်ရွေးပါ"
                narrationUri == null -> "မြန်မာအသံဖိုင်ကို အရင်ရွေးပါ"
                else -> "ဖိုင်နှစ်ခုလုံး ရွေးပြီးပါပြီ။ Scene matching နှင့် MP4 export engine ကို နောက်အဆင့်တွင် ချိတ်ဆက်ရပါမည်။"
            }
            Toast.makeText(this, missing, Toast.LENGTH_LONG).show()
        }
        root.addView(title("မှတ်ချက် — ဤ build သည် ဖိုင်ရွေးချယ်နိုင်သော အခြေခံ APK ဖြစ်သည်။ အလိုအလျောက် scene matching၊ အသံအမြန်နှုန်းညှိခြင်းနှင့် MP4 export မပါသေးပါ။", 13f).apply {
            setPadding(0, 28, 0, 0)
        })
        setContentView(root)
    }
}
