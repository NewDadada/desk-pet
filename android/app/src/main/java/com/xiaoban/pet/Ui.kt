package com.xiaoban.pet

import android.content.Context
import kotlin.math.roundToInt

/** dp → px 的简写，悬浮窗里到处都要用来算窗口尺寸和边距 */
fun Context.dp(value: Int): Int = (value * resources.displayMetrics.density).roundToInt()
