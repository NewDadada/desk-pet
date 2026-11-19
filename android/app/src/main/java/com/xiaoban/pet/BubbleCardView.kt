package com.xiaoban.pet

import android.content.Context
import android.text.TextUtils
import android.util.AttributeSet
import android.view.Gravity
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat

/**
 * 半透明气泡卡片：玻璃质感的圆角白底 + 标题 + 正文 + 最多三个快捷按钮。
 * 纯代码构建，方便后续换成 XML 布局或 Compose。
 *
 * 布局要点：整体宽度跟随内容（wrap_content），关闭按钮浮在右上角，
 * 所以内容区右侧留了 34dp 给「×」，避免标题压到按钮上。
 */
class BubbleCardView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : FrameLayout(context, attrs) {

    /** 点了快捷按钮，回传 quick_actions 里的 id */
    var onAction: ((String) -> Unit)? = null

    /** 点了右上角关闭 */
    var onClose: (() -> Unit)? = null

    private lateinit var titleView: TextView
    private lateinit var bodyView: TextView
    private lateinit var actionRow: LinearLayout

    init {
        setBackgroundResource(R.drawable.bg_bubble)
        alpha = 0f          // 由 Service 淡入
        isClickable = true  // 吃掉卡片内部的点击，避免穿透到下层应用

        val column = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            // 右边距加大，给浮在角落的「×」让位
            setPadding(context.dp(16), context.dp(12), context.dp(34), context.dp(14))
        }

        titleView = TextView(context).apply {
            textSize = 12f
            setTextColor(ContextCompat.getColor(context, R.color.bubble_title))
            isSingleLine = true
            ellipsize = TextUtils.TruncateAt.END
            maxWidth = context.dp(210)
        }

        bodyView = TextView(context).apply {
            textSize = 16f
            setTextColor(ContextCompat.getColor(context, R.color.bubble_body))
            setLineSpacing(context.dp(5).toFloat(), 1f)
            setPadding(0, context.dp(6), 0, context.dp(10))
            maxWidth = context.dp(240) // 气泡最宽约 290dp，避免长文本横跨整屏
        }

        actionRow = LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
        }

        column.addView(titleView)
        column.addView(bodyView)
        column.addView(actionRow)
        addView(column, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT))

        val closeView = TextView(context).apply {
            text = "×"
            textSize = 19f
            gravity = Gravity.CENTER
            setTextColor(ContextCompat.getColor(context, R.color.bubble_close))
            isClickable = true
            setOnClickListener { onClose?.invoke() }
        }
        addView(
            closeView,
            LayoutParams(context.dp(32), context.dp(32)).apply {
                gravity = Gravity.TOP or Gravity.END
                topMargin = context.dp(2)
                marginEnd = context.dp(2)
            }
        )
    }

    /**
     * @param actions 元素为 id to label，与协议 quick_actions 一一对应，超过 3 个只取前 3 个
     */
    fun bind(title: String, body: String, actions: List<Pair<String, String>>) {
        titleView.text = title
        bodyView.text = body
        actionRow.removeAllViews()

        actions.take(3).forEach { (id, label) ->
            val button = TextView(context).apply {
                text = label
                textSize = 15f
                gravity = Gravity.CENTER
                setTextColor(ContextCompat.getColor(context, R.color.bubble_action_text))
                setBackgroundResource(R.drawable.bg_bubble_action)
                setPadding(context.dp(20), context.dp(8), context.dp(20), context.dp(8))
                isClickable = true
                setOnClickListener { onAction?.invoke(id) }
            }
            actionRow.addView(
                button,
                LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { marginEnd = context.dp(8) }
            )
        }
    }
}
