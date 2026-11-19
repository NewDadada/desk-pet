package com.xiaoban.pet

import android.Manifest
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat

/**
 * 只是一个「权限开关面板」：解释用途 → 要悬浮窗权限 → 要通知权限 → 启动前台服务。
 */
class MainActivity : AppCompatActivity() {

    private lateinit var statusText: TextView

    /** 从系统「显示在其他应用上层」设置页回来，如果已授权就直接把桌宠拉起来 */
    private val overlaySettingsLauncher =
        registerForActivityResult(ActivityResultContracts.StartActivityForResult()) {
            refreshStatus()
            if (OverlayPermission.isGranted(this)) {
                ensureNotificationThenStart()
            }
        }

    /** 通知被拒也照样启动：前台服务能跑，只是通知栏看不到 */
    private val notificationLauncher =
        registerForActivityResult(ActivityResultContracts.RequestPermission()) {
            startPetService()
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        statusText = findViewById(R.id.status_text)

        findViewById<Button>(R.id.btn_start).setOnClickListener { ensureOverlayThenStart() }
        findViewById<Button>(R.id.btn_stop).setOnClickListener {
            stopService(Intent(this, FloatingPetService::class.java))
            Toast.makeText(this, "小伴已收起", Toast.LENGTH_SHORT).show()
        }
    }

    override fun onResume() {
        super.onResume()
        refreshStatus()
    }

    private fun ensureOverlayThenStart() {
        if (!OverlayPermission.isGranted(this)) {
            Toast.makeText(this, "请先打开「显示在其他应用上层」", Toast.LENGTH_LONG).show()
            openOverlaySettings()
            return
        }
        ensureNotificationThenStart()
    }

    /** 带包名的 Intent 在个别 ROM 上不认，兜底到通用设置页；再不行就提示手动路径 */
    private fun openOverlaySettings() {
        try {
            overlaySettingsLauncher.launch(OverlayPermission.settingsIntent(this))
        } catch (e: ActivityNotFoundException) {
            try {
                overlaySettingsLauncher.launch(OverlayPermission.settingsIntentFallback())
            } catch (e2: ActivityNotFoundException) {
                Toast.makeText(
                    this,
                    "请手动到：设置 → 应用 → 小伴 → 显示在其他应用上层",
                    Toast.LENGTH_LONG
                ).show()
            }
        }
    }

    private fun ensureNotificationThenStart() {
        val needNotificationPermission =
            Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                ContextCompat.checkSelfPermission(
                    this,
                    Manifest.permission.POST_NOTIFICATIONS
                ) != PackageManager.PERMISSION_GRANTED

        if (needNotificationPermission) {
            notificationLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        } else {
            startPetService()
        }
    }

    private fun startPetService() {
        ContextCompat.startForegroundService(
            this,
            Intent(this, FloatingPetService::class.java)
        )
        Toast.makeText(this, "小伴出来了，回到桌面看看", Toast.LENGTH_SHORT).show()
    }

    private fun refreshStatus() {
        statusText.text = if (OverlayPermission.isGranted(this)) {
            "悬浮窗权限：已开启"
        } else {
            "悬浮窗权限：未开启（点击「开启桌宠」去打开）"
        }
    }
}
