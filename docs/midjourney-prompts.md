# Midjourney 提示词 · 3D 桌宠「小伴」

五条提示词，一套角色、一套材质光影、一套构图。第 1 条出角色基准图，第 2–5 条对应待机 / 思考 / 警报 / 温馨四种状态。

**使用方法**

1. 先跑 `01`，从四张里挑一张最满意的，放大（U）并保存链接；
2. 把链接填进 `02`–`05` 的 `--cref` 位置（v7 可改用 `--oref <url> --ow 100`）；
3. 五张并排比对：头身比、眼睛间距、天线角度、高光方向必须一致，不一致就回到第 1 步。

---

## 01 · 角色基准图

```text
character design reference sheet, a palm-sized round dumpling-shaped desktop pet, two big glossy dark eyes with warm highlights, tiny stubby arms and feet, a small leaf-shaped antenna on top of its head, a tiny stitched smile, no clothes, shown in front view, three-quarter view and side view, plus one face close-up, arranged in a clean grid, soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream and apricot palette with a single teal accent, soft studio softbox lighting with gentle rim light, subtle contact shadow, clean pure white seamless background, centered composition, generous negative space, high detail, octane render, 8k, product presentation sheet, consistent proportions and volume --ar 3:2 --style raw --v 7 --no text, watermark, logo, labels, extra limbs, extra characters, busy background
```

## 02 · 正常待机

```text
the desktop pet, a palm-sized round dumpling-shaped creature with two big glossy dark eyes, tiny stubby arms and feet, a small leaf-shaped antenna, tiny stitched smile, no clothes, sitting calmly at the bottom-right corner of a tidy desktop, idle pose, gently blinking, antenna glowing faint teal, soft breathing posture, a warm morning sunbeam from the left, light oak desk surface with a soft contact shadow, shallow depth of field, cozy and calm mood, desktop pet UI asset, soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream and apricot palette with a single teal accent, soft studio softbox lighting with gentle rim light, clean pure white seamless background, centered composition, high detail, octane render, 8k --ar 1:1 --style raw --v 7 --cref <01 的图片链接> --cw 100 --no text, watermark, logo, extra limbs, extra characters, busy background, harsh shadows
```

## 03 · 认真思考

```text
the desktop pet, a palm-sized round dumpling-shaped creature with two big glossy dark eyes, tiny stubby arms and feet, a small leaf-shaped antenna, tiny stitched smile, no clothes, sitting with one stubby arm resting on its chin, head tilted, eyes looking up and to the left, three tiny floating dots above its head, small translucent amber holographic cards orbiting slowly around it, warm amber inner glow, focused but friendly expression, soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream and apricot palette with a single amber accent, soft studio softbox lighting with gentle rim light, clean pure white seamless background, centered composition, high detail, octane render, 8k --ar 1:1 --style raw --v 7 --cref <01 的图片链接> --cw 100 --no text, watermark, logo, extra limbs, extra characters, busy background, harsh shadows
```

## 04 · 警报闪烁

```text
the desktop pet, a palm-sized round dumpling-shaped creature with two big glossy dark eyes, tiny stubby arms and feet, a small leaf-shaped antenna, no clothes, in alert state, leaning forward protectively, eyes wide and glowing warm red, antenna flashing red, a translucent pulsing red warning ring around its body, a small glowing shield hologram in front of it, urgent but not frightening, red-orange rim light, soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream base palette with a single warning-red accent, soft studio softbox lighting with gentle rim light, clean pure white seamless background, centered composition, high detail, octane render, 8k --ar 1:1 --style raw --v 7 --cref <01 的图片链接> --cw 100 --no text, watermark, logo, extra limbs, extra characters, busy background, photorealistic human
```

## 05 · 温馨互动

```text
the desktop pet, a palm-sized round dumpling-shaped creature with two big glossy dark eyes, tiny stubby arms and feet, a small leaf-shaped antenna, no clothes, hugging a tiny glowing heart with both stubby arms, eyes closed in happy curved arcs, faint blush on its cheeks, soft peach-pink glow, warm bokeh in the background, tender and safe feeling, soft matte vinyl toy 3D render, Pixar-style stylized character, clay-like subsurface scattering, rounded chubby silhouette, warm cream and apricot palette with a single peach accent, soft studio softbox lighting with gentle rim light, clean pure white seamless background, centered composition, high detail, octane render, 8k --ar 1:1 --style raw --v 7 --cref <01 的图片链接> --cw 100 --no text, watermark, logo, extra limbs, extra characters, busy background
```

---

## 参数说明

| 参数 | 作用 | 建议 |
|---|---|---|
| `--ar` | 画幅 | 基准图 3:2，四状态 1:1（便于切成 512×512 素材） |
| `--style raw` | 减少默认审美干预 | 固定使用，四张风格才统一 |
| `--v 7` | 模型版本 | 团队统一；若用 6.1 则同步改 `--cref` 写法 |
| `--cref <url> --cw 100` | 角色一致性 | 基准图作参考；不够像时提到 120–150 |
| `--oref <url> --ow 100` | v7 全能参考 | 比 `--cref` 更强，优先尝试 |
| `--sref <url> --sw 60` | 风格一致性 | 用最满意的一张作风格参考，60 起调 |
| `--seed <num>` | 构图稳定 | 同一 seed 跑四种状态，构图更接近 |
| `--no` | 负面词 | 五条保持一致，不要临时加词 |

**色板**（四张图里不要出现新色相）：奶油 `#F7E3C9`、杏 `#F0B07A`、青 `#5FA8A0`、警报红 `#E4573F`、暖粉 `#F3B4A8`。

**导出**：去背成透明 PNG → 统一裁切 512×512 → 桌面端 25 fps 播放四帧循环（待机 / 思考 / 警报 / 温馨）→ 警报状态额外做 2 帧闪烁，避免持续红屏。
