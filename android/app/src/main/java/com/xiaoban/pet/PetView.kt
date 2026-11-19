package com.xiaoban.pet

import android.content.Context
import android.util.AttributeSet
import android.view.Gravity
import android.widget.FrameLayout
import android.widget.TextView

/**
 * 桌面上的那只会动的小家伙本体。
 * 这里只负责「长什么样」，拖动 / 吸附 / 点击都在 FloatingPetService 里处理。
 */
class PetView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : FrameLayout(context, attrs) {

    init {
        setBackgroundResource(R.drawable.bg_pet)
        val emoji = TextView(context).apply {
            text = "🐥"
            textSize = 30f
            gravity = Gravity.CENTER
        }
        addView(
            emoji,
            LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT)
        )
        contentDescription = "小伴：点一下看提醒，按住可以拖到边上"
    }
}
