# Android 端 · 桌宠悬浮窗基础版

对应《接口协议》V1.0 的客户端形态：一只常驻桌面的悬浮球，可拖动、贴边、点开气泡。本文档同时是**权限配置与报错排查手册**。

## 1. 这一版做了什么

| 能力 | 实现位置 |
|---|---|
| 悬浮窗常驻（浮在所有应用之上） | `FloatingPetService` + `TYPE_APPLICATION_OVERLAY` |
| 自由拖动 | `PetDragListener`：按住记起点，位移超过 touchSlop 才判定为拖动 |
| 松手边缘吸附 | `snapToEdge()`：按桌宠中心点在哪半边，200ms 缓动吸附到左/右边缘 |
| 单击弹出半透明气泡 | `showBubble()` + `BubbleCardView`，假数据来自 `FakeData` |
| 气泡 8 秒自动收起 | `FakeData.TIMEOUT_MS`，对齐协议 `timeout_ms` |
| 旋转 / 分屏后位置不丢 | `ComponentCallbacks.onConfigurationChanged` 重新夹紧 |
| 权限引导 | `MainActivity`：悬浮窗 → 通知 → 启动服务 |

## 2. 跑起来

环境：

- Android Studio Ladybug 及以上（自带 JDK 17，**不要用系统里的 JDK 24** 去跑 Gradle）
- AGP 8.7.3 / Gradle 8.9+ / Kotlin 2.0.21
- compileSdk 35，minSdk 26，targetSdk 35

步骤：

1. Android Studio 打开 `android/` 目录，等待 Sync；
2. 首次打开若提示缺少 Gradle Wrapper，选「使用本机 Gradle」或执行 `gradle wrapper --gradle-version 8.9` 生成；
3. 连真机运行 → 点「开启桌宠」→ 跳到系统设置页打开「显示在其他应用上层」→ 返回；
4. 回到桌面，小伴出现在屏幕右侧，可拖动、可点击。

> 仓库里没有 `local.properties`，Android Studio 首次 Sync 会自动写入本机 SDK 路径，属正常现象。

## 3. 四个权限，缺一个会怎样

| 权限 / 声明 | 类型 | 写在哪 | 缺失后的现象 |
|---|---|---|---|
| `SYSTEM_ALERT_WINDOW` | 特殊权限（AppOps），**不是运行时权限** | 清单声明 + 用户手动开启 | `BadTokenException: permission denied for this window type`，`addView` 直接失败 |
| `FOREGROUND_SERVICE` | 普通权限，安装即得 | 清单声明 | 8.0+ 上前台服务无法启动，进程随时被回收，悬浮窗闪没 |
| `FOREGROUND_SERVICE_SPECIAL_USE` | 普通权限，API 34+ | 清单声明 + `foregroundServiceType` | Android 14 上启动即崩 `SecurityException` |
| `POST_NOTIFICATIONS` | 运行时权限，API 33+ | 代码请求 | 服务能跑，但通知栏看不到，用户以为没启动 |

### 3.1 悬浮窗权限（最容易踩）

清单里这一行**只是声明用途**，不代表已授权：

```xml
<uses-permission android:name="android.permission.SYSTEM_ALERT_WINDOW" />
```

运行时必须同时满足两件事，缺一不可：

```kotlin
// ① 判断
if (!Settings.canDrawOverlays(context)) {
    // ② 跳系统设置（带 package: 可直达本应用）
    context.startActivity(
        Intent(
            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
            Uri.parse("package:${context.packageName}")
        )
    )
}
```

授权状态可能滞后，**回到应用后要重新判断**，不能假设「用户点了就一定有」。代码里 `MainActivity.overlaySettingsLauncher` 就是这么做的。

### 3.2 Android 14 前台服务类型

`targetSdk ≥ 34` 时，服务必须声明类型并在启动时传入，两个位置要一致：

```xml
<service
    android:name=".FloatingPetService"
    android:exported="false"
    android:foregroundServiceType="specialUse">
    <property
        android:name="android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE"
        android:value="floating_pet_overlay: 桌面常驻桌宠悬浮窗，用户可随时关闭" />
</service>
```

```kotlin
val type = if (Build.VERSION.SDK_INT >= 34)
    ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0
ServiceCompat.startForeground(this, NOTIFICATION_ID, notification, type)
```

`specialUse` 适用于「不属于其他任何类型、但用户明确可感知」的常驻服务，桌宠正好属于这一类；上架 Google Play 时需要在审核表单里填写具体用途，侧载调试不受影响。

## 4. 各机型手动授权路径

| 系统 | 路径 |
|---|---|
| 原生 Android 13 / 14 | 设置 → 应用 → 小伴 → 显示在其他应用上层 |
| MIUI / HyperOS | 设置 → 应用设置 → 应用管理 → 小伴 → 权限管理 → **显示悬浮窗** + **后台弹出界面**；另需「自启动」 |
| EMUI / HarmonyOS | 设置 → 应用 → 应用管理 → 小伴 → 权限 → 悬浮窗 |
| ColorOS / OriginOS | 设置 → 应用管理 → 小伴 → 权限 → 悬浮窗 / 显示在其他应用上层 |
| Android 13+ 侧载 APK | 若开关是灰的：应用信息 → 右上角「⋮」→ **允许受限制的设置** |

> 国产 ROM 的「后台弹出界面」没有标准 API，只能靠 `Build.MANUFACTURER` 判断后引导用户手动打开，或直接提示「如果看不到小伴，请到手机管家开启悬浮窗权限」。

## 5. 报错对照表（含具体改法）

| # | 报错 / 现象 | 根因 | 改哪里 |
|---|---|---|---|
| 1 | `BadTokenException: Unable to add window android.view.ViewRootImpl$W@... -- permission denied for this window type` | 没有 `SYSTEM_ALERT_WINDOW`，或授权未生效 | `addView` 前必须 `Settings.canDrawOverlays()` 为 true；参考 3.1 |
| 2 | `BadTokenException: Unable to add window -- token null is not valid; is your activity running?` | 用了 `TYPE_APPLICATION`（必须挂在 Activity 上） | 悬浮窗一律用 `TYPE_APPLICATION_OVERLAY`（本项目 minSdk 26，无需兼容 `TYPE_PHONE`） |
| 3 | `IllegalArgumentException: Window type ... is not allowed` / 加窗成功但界面不显示 | ROM 拦截（受限设置、工作资料、儿童模式） | 设置里对本应用放开「显示在其他应用上层 / 后台弹出界面」；`adb shell appops set com.xiaoban.pet SYSTEM_ALERT_WINDOW allow` |
| 4 | `MissingForegroundServiceTypeException: Starting FGS without a type targetSdk=34` | 14+ 声明缺失 | 清单 `foregroundServiceType` + `startForeground(..., type)` 双改，见 3.2 |
| 5 | `SecurityException: Starting FGS with type specialUse ... requires permissions: android.permission.FOREGROUND_SERVICE_SPECIAL_USE` | 缺权限声明 | 清单加 `FOREGROUND_SERVICE_SPECIAL_USE` |
| 6 | `ForegroundServiceStartNotAllowedException: Not allowed to start service Intent ... app is in background` | Android 12+ 后台启动前台服务限制 | 只能从可见的 Activity 里 `startForegroundService`；不要在 `Application.onCreate`、广播、定时任务里直接起 |
| 7 | `RemoteServiceException: Bad notification for startForeground` / `Invalid channel` | 渠道未创建、小图标不合法 | 先 `createNotificationChannel`；通知小图标必须是**纯白剪影**，不能是 adaptive icon 或彩色图 |
| 8 | 服务在跑但通知栏没有 | 没申请 `POST_NOTIFICATIONS`（13+）或渠道被用户关掉 | 运行时请求通知权限；引导用户到「通知 → 小伴」开启 |
| 9 | 悬浮窗不出现也不报错 | 视图宽高为 0、被 `FLAG_NOT_TOUCHABLE`、或被 ROM 后台限制 | `adb shell dumpsys window windows \| findstr xiaoban` 看窗口是否在列表里；检查 `addView` 的 width/height |
| 10 | 拖动没反应 | `onTouch` 没 `return true`，或事件被父容器拦截 | ACTION_DOWN 起每次都要返回 true（本代码在 `else` 之外统一返回） |
| 11 | 拖到状态栏附近后回不来 | `FLAG_LAYOUT_NO_LIMITS` 允许坐标越界，没人夹回去 | 松手 / 配置变化时都要 `clampPet()`，本代码两处都做了 |
| 12 | 授权了还报 1 号错误 | 部分 ROM 授权后要杀进程重开；或权限被「应用锁 / 隐私保护」撤销 | `adb shell am force-stop com.xiaoban.pet` 后重开；换真机复测 |

## 6. adb 速查

```bash
# 免手点，直接给悬浮窗权限（调试用，正式版仍需引导用户）
adb shell appops set com.xiaoban.pet SYSTEM_ALERT_WINDOW allow
adb shell appops get com.xiaoban.pet SYSTEM_ALERT_WINDOW

# 看窗口到底加没加上
adb shell dumpsys window windows | findstr xiaoban      # Windows cmd
adb shell dumpsys window windows | Select-String xiaoban # PowerShell

# 只看本应用日志（代码里 TAG = XiaobanPet）
adb logcat -s XiaobanPet:V AndroidRuntime:E

# 改完权限状态不确定时，强制重启应用
adb shell am force-stop com.xiaoban.pet
```

## 7. 代码结构

```
app/src/main/java/com/xiaoban/pet/
├── MainActivity.kt          # 权限引导面板：悬浮窗 → 通知 → 启动服务
├── FloatingPetService.kt    # 核心：前台服务 + 两个 WindowManager 窗口 + 拖动/吸附/气泡
├── BubbleCardView.kt        # 半透明气泡卡片（纯代码构建，最多 3 个快捷按钮）
├── PetView.kt               # 桌宠本体外观（渐变圆 + emoji，后续可换 Lottie）
├── FakeData.kt              # 假数据，字段对齐协议 action_suggestion
├── OverlayPermission.kt     # 悬浮窗权限判断 + 跳转 Intent
└── Ui.kt                    # dp → px
```

窗口参数速记：

- 桌宠：`TYPE_APPLICATION_OVERLAY` + `FLAG_NOT_FOCUSABLE` + `FLAG_LAYOUT_NO_LIMITS`，72dp 见方；
- 气泡：`TYPE_APPLICATION_OVERLAY` + `FLAG_NOT_FOCUSABLE | FLAG_NOT_TOUCH_MODAL | FLAG_LAYOUT_NO_LIMITS`，`WRAP_CONTENT`；
- 两个窗口都要 `PixelFormat.TRANSLUCENT`，否则圆角会变成黑底。

## 8. 和接口协议的对接点

收到 `/v1/analyze` 的 `data` 后，只改 `showBubble()` 的数据来源即可：

| 协议字段 | 现在 | 接入后 |
|---|---|---|
| `action_suggestion.bubble_text` | `FakeData.BUBBLE_TEXT` | 直接替换 |
| `action_suggestion.quick_actions` | `FakeData.QUICK_ACTIONS` | 转成 `List<Pair<id,label>>`，超过 3 个截断 |
| `action_suggestion.timeout_ms` | `FakeData.TIMEOUT_MS` | P0 为 0 时不自动收起，需要另加「必须点按钮」逻辑 |
| `action_suggestion.priority` | 未使用 | `P0` 走强提醒（全屏遮罩），`P2` 改成通知红点，`P3` 静默入库 |
| `speech` | 未使用 | 接入 TTS 后播报，注意老人端音量与语速 |

`FakeData` 的文案就是协议 7.1 吃药提醒样例，联调时可直接对比气泡显示是否与 Mock 一致。

## 9. 已知边界与下一步

- **气泡不拦截外部点击**：符合「不打扰」，关闭方式有三种——点 ×、8 秒自动收起、再点一次小伴。若要「点屏幕任意处关闭」，需在气泡下方垫一层全屏透明窗口来吞掉那一次点击（或改用 `PopupWindow` 的 `setOutsideTouchable`），代价是用户会点空一次，老年端建议保持现状。
- **未适配安全区**：刘海屏、手势导航条附近的位置会被系统栏遮住一部分，下一步用 `WindowInsets` 算可用区域。
- **未做开机自启 / 保活**：需要 `BootReceiver` + 电池优化白名单引导，且启动前必须再判一次悬浮窗权限。
- **桌宠还是静态 emoji**：`PetView` 换成 `LottieAnimationView` 即可接 PRD 的待机 / 思考 / 警报 / 温馨四态，窗口大小改 `WRAP_CONTENT`。
- **无拖拽惯性、无上下边吸附**：需要的话在 `snapToEdge()` 里比较 `dx` 与 `dy`，决定吸哪条边。
- **通知点击不回到 Activity**：加 `PendingIntent` + `setContentIntent` 即可。
