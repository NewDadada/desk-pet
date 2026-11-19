package com.xiaoban.pet

/**
 * 先用假数据跑通交互，后续替换成接口协议里的 action_suggestion：
 *   bubble_text  → BUBBLE_TEXT
 *   quick_actions→ QUICK_ACTIONS（最多 3 个）
 *   timeout_ms   → TIMEOUT_MS（P0 时为 0，表示不自动收起）
 *
 * 对应《接口协议》4.3.1 与 7.1 的吃药提醒样例。
 */
object FakeData {

    /** 气泡正文，协议要求 ≤ 30 字、称呼用「您」 */
    const val BUBBLE_TEXT = "您今晚 20:00 该吃降压药了，1 片，饭后。"

    /** 气泡自动收起时间（毫秒），取协议默认值 8000 */
    const val TIMEOUT_MS = 8_000L

    /** id → 显示文案，与协议 quick_actions 的 {id,label} 一致 */
    val QUICK_ACTIONS: List<Pair<String, String>> = listOf(
        "done" to "吃了",
        "later" to "等会儿"
    )

    fun labelOf(id: String): String =
        QUICK_ACTIONS.firstOrNull { it.first == id }?.second ?: id
}
