package com.xiaoban.pet

import android.animation.ValueAnimator
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.Service
import android.content.ComponentCallbacks
import android.content.Intent
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.PixelFormat
import android.graphics.Point
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import android.view.Gravity
import android.view.HapticFeedbackConstants
import android.view.MotionEvent
import android.view.View
import android.view.ViewConfiguration
import android.view.WindowManager
import android.view.animation.DecelerateInterpolator
import android.widget.Toast
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.view.doOnLayout
import kotlin.math.hypot

/**
 * 桌宠的全部窗口逻辑：
 *   1. 前台服务保活（8.0+ 必须，否则悬浮窗所在的进程会被回收）；
 *   2. TYPE_APPLICATION_OVERLAY 加两个窗口：桌宠本体 + 半透明气泡卡片；
 *   3. 拖动、松手自动吸附到最近的左/右边缘；
 *   4. 单击弹出气泡（假数据），8 秒自动收起。
 */
class FloatingPetService : Service() {

    private lateinit var windowManager: WindowManager

    // 桌宠本体窗口
    private var petView: PetView? = null
    private var petParams: WindowManager.LayoutParams? = null

    // 气泡卡片窗口（同一时刻最多一个）
    private var bubbleView: BubbleCardView? = null
    private var bubbleParams: WindowManager.LayoutParams? = null

    private val mainHandler = Handler(Looper.getMainLooper())
    private var snapAnimator: ValueAnimator? = null
    private val hideBubbleRunnable = Runnable { hideBubble() }

    /** 旋转屏幕、分屏、改分辨率时，把窗口重新夹回屏幕内 */
    private val configCallbacks = object : ComponentCallbacks {
        override fun onConfigurationChanged(newConfig: Configuration) {
            hideBubble()
            val view = petView ?: return
            val params = petParams ?: return
            val (screenW, screenH) = screenSize()
            params.x = params.x.coerceIn(0, (screenW - view.width).coerceAtLeast(0))
            params.y = params.y.coerceIn(0, (screenH - view.height).coerceAtLeast(0))
            safeUpdate(view, params)
        }

        override fun onLowMemory() = Unit
    }

    override fun onCreate() {
        super.onCreate()
        windowManager = getSystemService(WindowManager::class.java)
        createNotificationChannel()
        registerComponentCallbacks(configCallbacks)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // 必须先把前台通知挂上：startForegroundService 启动后 5 秒内不调用 startForeground 会崩
        goForeground()

        if (!Settings.canDrawOverlays(this)) {
            Log.e(TAG, "缺少 SYSTEM_ALERT_WINDOW，无法 addView，服务自行停止")
            toast("没有「显示在其他应用上层」权限，小伴出不来了")
            stopSelf()
            return START_NOT_STICKY
        }

        if (petView == null) addPet()
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        mainHandler.removeCallbacksAndMessages(null)
        snapAnimator?.cancel()
        snapAnimator = null
        unregisterComponentCallbacks(configCallbacks)

        // 先摘气泡再摘桌宠，避免气泡 still attached 时报 WindowLeaked
        bubbleView?.let { removeSafely(it) }
        bubbleView = null
        petView?.let { removeSafely(it) }
        petView = null

        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    // ---------------------------------------------------------------------
    // 前台服务
    // ---------------------------------------------------------------------

    private fun goForeground() {
        val notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_stat_pet)
            .setContentTitle(getString(R.string.fgs_title))
            .setContentText(getString(R.string.fgs_text))
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setOngoing(true)
            .build()

        // Android 14 起必须把类型一起传进来，且要与清单里的 foregroundServiceType 一致
        val foregroundType =
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            } else {
                0
            }
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, foregroundType)
    }

    private fun createNotificationChannel() {
        val manager = getSystemService(NotificationManager::class.java)
        val channel = NotificationChannel(
            CHANNEL_ID,
            getString(R.string.fgs_channel_name),
            NotificationManager.IMPORTANCE_LOW // 低 importance：不出声、不弹横幅
        ).apply {
            description = getString(R.string.fgs_channel_desc)
            setShowBadge(false)
        }
        manager.createNotificationChannel(channel)
    }

    // ---------------------------------------------------------------------
    // 桌宠本体窗口
    // ---------------------------------------------------------------------

    private fun addPet() {
        val size = dp(72)
        val (screenW, screenH) = screenSize()

        val view = PetView(this)
        val params = WindowManager.LayoutParams(
            size,
            size,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY, // 8.0 以下没有这个常量，minSdk 已限制 26
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or      // 不抢输入焦点，否则会顶掉输入法
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS, // 允许坐标越过状态栏，便于贴边
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = screenW - size - dp(12)
            y = screenH / 3
        }

        view.setOnTouchListener(PetDragListener())
        try {
            windowManager.addView(view, params)
        } catch (e: WindowManager.BadTokenException) {
            // 权限被系统拒掉 / 授权状态还没生效时的兜底
            Log.e(TAG, "addView 失败，检查 SYSTEM_ALERT_WINDOW 是否真的已授予", e)
            toast("悬浮窗被系统拒绝了，请到设置里重新打开权限")
            stopSelf()
            return
        }

        petView = view
        petParams = params
    }

    /**
     * 拖动 + 松手吸附 + 轻点。
     * 判定顺序：ACTION_DOWN 记起点；移动超过 touchSlop 才算拖；抬手时没拖过且够快，才算点击。
     */
    private inner class PetDragListener : View.OnTouchListener {

        private val touchSlop = ViewConfiguration.get(this@FloatingPetService).scaledTouchSlop

        private var downRawX = 0f
        private var downRawY = 0f
        private var startX = 0
        private var startY = 0
        private var downAt = 0L
        private var dragging = false

        override fun onTouch(v: View, event: MotionEvent): Boolean {
            val params = petParams ?: return false

            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    snapAnimator?.cancel()
                    downRawX = event.rawX
                    downRawY = event.rawY
                    startX = params.x
                    startY = params.y
                    downAt = SystemClock.uptimeMillis()
                    dragging = false
                    v.animate().scaleX(0.93f).scaleY(0.93f).setDuration(80).start()
                }

                MotionEvent.ACTION_MOVE -> {
                    val dx = event.rawX - downRawX
                    val dy = event.rawY - downRawY
                    if (!dragging && hypot(dx, dy) > touchSlop) {
                        dragging = true
                        hideBubble() // 拖动时收起气泡，避免两个窗口位置错开
                    }
                    if (dragging) {
                        params.x = (startX + dx).toInt()
                        params.y = (startY + dy).toInt()
                        clampPet(params)
                        safeUpdate(v, params)
                    }
                }

                MotionEvent.ACTION_UP -> {
                    v.animate().scaleX(1f).scaleY(1f).setDuration(80).start()
                    val isTap = !dragging && SystemClock.uptimeMillis() - downAt < TAP_TIMEOUT_MS
                    if (isTap) {
                        v.performHapticFeedback(HapticFeedbackConstants.VIRTUAL_KEY)
                        onPetTapped()
                    } else {
                        snapToEdge()
                    }
                }

                MotionEvent.ACTION_CANCEL -> {
                    v.animate().scaleX(1f).scaleY(1f).setDuration(80).start()
                    snapToEdge()
                }

                else -> return false
            }
            return true
        }
    }

    /** 把桌宠夹在屏幕内，防止 FLAG_LAYOUT_NO_LIMITS 下拖出屏幕找不回来 */
    private fun clampPet(params: WindowManager.LayoutParams) {
        val view = petView ?: return
        val (screenW, screenH) = screenSize()
        val width = if (view.width > 0) view.width else params.width
        val height = if (view.height > 0) view.height else params.height
        params.x = params.x.coerceIn(0, (screenW - width).coerceAtLeast(0))
        params.y = params.y.coerceIn(0, (screenH - height).coerceAtLeast(0))
    }

    /** 松手后按「中心点在哪半边」吸附到最近的一条竖边 */
    private fun snapToEdge() {
        val view = petView ?: return
        val params = petParams ?: return
        val (screenW, _) = screenSize()
        val width = if (view.width > 0) view.width else params.width
        val maxX = (screenW - width).coerceAtLeast(0)
        val targetX = if (params.x + width / 2f < screenW / 2f) 0 else maxX
        if (params.x == targetX) return

        snapAnimator?.cancel()
        snapAnimator = ValueAnimator.ofInt(params.x, targetX).apply {
            duration = 200
            interpolator = DecelerateInterpolator()
            addUpdateListener { animator ->
                // 动画期间视图可能已被移除（服务被杀），这里必须再判一次
                if (petView !== view) return@addUpdateListener
                params.x = animator.animatedValue as Int
                clampPet(params)
                safeUpdate(view, params)
            }
            start()
        }
    }

    // ---------------------------------------------------------------------
    // 气泡卡片窗口
    // ---------------------------------------------------------------------

    private fun onPetTapped() {
        if (bubbleView != null) hideBubble() else showBubble()
    }

    private fun showBubble() {
        hideBubble()

        val card = BubbleCardView(this)
        card.bind(
            title = getString(R.string.bubble_title),
            body = FakeData.BUBBLE_TEXT,
            actions = FakeData.QUICK_ACTIONS
        )
        card.onAction = { id ->
            toast("您点了「${FakeData.labelOf(id)}」（当前是假数据）")
            hideBubble()
        }
        card.onClose = { hideBubble() }

        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or     // 不抢焦点：不弹输入法、不挡返回键
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or // 窗口外的触摸仍交给下层应用
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.START
            x = petParams?.x ?: 0
            y = petParams?.y ?: 0
        }

        try {
            windowManager.addView(card, params)
        } catch (e: WindowManager.BadTokenException) {
            Log.e(TAG, "气泡窗口 addView 失败", e)
            toast("气泡弹不出来了，请重新打开悬浮窗权限")
            return
        }

        bubbleView = card
        bubbleParams = params

        // 第一帧量出真实宽高后再定位，否则 width/height 还是 0
        card.doOnLayout { positionBubble() }
        card.animate().alpha(1f).setDuration(120).start()

        // 协议里的 timeout_ms：8 秒后自动收起，避免一直挡在屏幕上
        mainHandler.removeCallbacks(hideBubbleRunnable)
        mainHandler.postDelayed(hideBubbleRunnable, FakeData.TIMEOUT_MS)
    }

    /** 气泡优先放在桌宠右侧；右边放不下就翻到左边；上下夹回屏幕内 */
    private fun positionBubble() {
        val pet = petView ?: return
        val petWindow = petParams ?: return
        val card = bubbleView ?: return
        val cardWindow = bubbleParams ?: return

        val cardWidth = card.width
        val cardHeight = card.height
        if (cardWidth <= 0 || cardHeight <= 0) {
            // 极少数机型首帧尺寸为 0：下一帧再量一次，仍为 0 就放弃，避免死循环
            card.post { if (card.width > 0 && card.height > 0) positionBubble() }
            return
        }

        val (screenW, screenH) = screenSize()
        val gap = dp(8)
        val petLeft = petWindow.x
        val petTop = petWindow.y
        val petRight = petLeft + pet.width
        val petBottom = petTop + pet.height

        var x = petRight + gap
        if (x + cardWidth > screenW - gap) {
            x = petLeft - gap - cardWidth
        }
        if (x < gap) {
            x = gap.coerceAtMost((screenW - cardWidth).coerceAtLeast(0))
        }

        val centeredY = petTop + (pet.height - cardHeight) / 2
        val maxY = (screenH - cardHeight - gap).coerceAtLeast(gap)
        val y = centeredY.coerceIn(gap, maxY)

        cardWindow.x = x
        cardWindow.y = y
        safeUpdate(card, cardWindow)
        Log.d(TAG, "气泡定位 pet=($petLeft,$petTop,$petRight,$petBottom) card=($x,$y,${x + cardWidth},${y + cardHeight})")
    }

    private fun hideBubble() {
        mainHandler.removeCallbacks(hideBubbleRunnable)
        val card = bubbleView ?: return
        bubbleView = null
        bubbleParams = null
        removeSafely(card)
    }

    // ---------------------------------------------------------------------
    // 工具方法
    // ---------------------------------------------------------------------

    /** 旋转 / 分屏后窗口可能已经不在，统一吞掉异常 */
    private fun safeUpdate(view: View, params: WindowManager.LayoutParams) {
        if (view.parent == null) return
        try {
            windowManager.updateViewLayout(view, params)
        } catch (e: IllegalArgumentException) {
            Log.w(TAG, "updateViewLayout 失败：视图已从 WindowManager 移除", e)
        }
    }

    private fun removeSafely(view: View) {
        try {
            windowManager.removeViewImmediate(view)
        } catch (e: IllegalArgumentException) {
            Log.w(TAG, "removeViewImmediate 失败：视图本来就不在", e)
        }
    }

    /** 当前可用的整屏尺寸（含状态栏、导航栏），API 30 起统一走 WindowMetrics */
    private fun screenSize(): Pair<Int, Int> {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val bounds = windowManager.currentWindowMetrics.bounds
            bounds.width() to bounds.height()
        } else {
            val point = Point()
            @Suppress("DEPRECATION")
            windowManager.defaultDisplay.getRealSize(point)
            point.x to point.y
        }
    }

    private fun toast(text: String) {
        Toast.makeText(this, text, Toast.LENGTH_SHORT).show()
    }

    companion object {
        private const val TAG = "XiaobanPet"
        private const val CHANNEL_ID = "pet_overlay_channel"
        private const val NOTIFICATION_ID = 1001
        private const val TAP_TIMEOUT_MS = 300L
    }
}
