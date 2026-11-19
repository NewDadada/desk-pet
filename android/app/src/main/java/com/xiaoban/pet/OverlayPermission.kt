package com.xiaoban.pet

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.Settings

/**
 * 「显示在其他应用上层」是特殊权限，只能由用户去系统设置里打开。
 * 这里只负责两件事：判断有没有、以及拼出跳转 Intent。
 */
object OverlayPermission {

    fun isGranted(context: Context): Boolean = Settings.canDrawOverlays(context)

    /**
     * 带 package: 的 Intent 能直达本应用设置页；
     * 极少数 ROM 不认这个 Intent，会抛 ActivityNotFoundException，调用方需要兜底。
     */
    fun settingsIntent(context: Context): Intent =
        Intent(
            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
            Uri.parse("package:${context.packageName}")
        )

    /** 兜底：不带包名的总览页，所有 ROM 都能打开 */
    fun settingsIntentFallback(): Intent =
        Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION)
}
