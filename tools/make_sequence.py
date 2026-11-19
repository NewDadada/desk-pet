# -*- coding: utf-8 -*-
"""生成协议文档里的时序图（Android / 后端 / 大模型 / 子女端）。"""
import os

from PIL import Image, ImageDraw

from make_flowcharts import F, arrow, INK, MUTED

SC = 2
W, H = 1700, 1010

ACTORS = [
    {"key": "A", "x": 250, "title": "老人端 Android", "sub": "桌宠 / 手机",
     "fill": (253, 235, 221), "border": (200, 106, 46), "text": (138, 74, 22)},
    {"key": "S", "x": 650, "title": "后端服务", "sub": "校验 / 落库 / 转发",
     "fill": (229, 242, 240), "border": (47, 111, 107), "text": (34, 94, 89)},
    {"key": "M", "x": 1050, "title": "AI 大模型", "sub": "只输出 JSON",
     "fill": (239, 235, 247), "border": (107, 91, 149), "text": (84, 70, 120)},
    {"key": "C", "x": 1450, "title": "子女端 Android", "sub": "只看结论",
     "fill": (236, 239, 249), "border": (78, 90, 156), "text": (62, 74, 132)},
]
X = {a["key"]: a["x"] for a in ACTORS}

HEAD_TOP, HEAD_H = 96, 84
LIFE_TOP, LIFE_BOTTOM = HEAD_TOP + HEAD_H + 18, 880

MSGS = [
    ("A", "S", "① POST /v1/analyze（文本 / OCR Base64）", False, 236),
    ("S", "M", "② 组装 Prompt，强制 json 输出", False, 320),
    ("M", "S", "③ 严格 JSON：intent / risk / action", True, 404),
    ("S", "S", "④ 校验字段，落库只存结论", False, 488),
    ("S", "A", "⑤ 200 返回 data", True, 572),
    ("A", "A", "⑥ 渲染桌宠动作 P0 / P1 / P3", False, 656),
    ("S", "C", "⑦ WS fraud.alert（脱敏）", True, 740),
    ("C", "S", "⑧ ack 确认", False, 824),
]


def header(d, a):
    x, w, h = a["x"], 300, HEAD_H
    y = HEAD_TOP
    d.rounded_rectangle([(x - w / 2) * SC, y * SC, (x + w / 2) * SC, (y + h) * SC],
                        radius=18 * SC, fill=a["fill"], outline=a["border"], width=int(2 * SC))
    d.text((x * SC, (y + 32) * SC), a["title"], font=F(25, bold=True), fill=a["text"], anchor="mm")
    d.text((x * SC, (y + 62) * SC), a["sub"], font=F(18), fill=(120, 116, 108), anchor="mm")


def selfcall(d, key, y, label_text):
    x = X[key]
    w, h = 54, 44
    arrow(d, (x + 2, y), (x + w, y), head=False, width=2.2)
    arrow(d, (x + w, y), (x + w, y + h), head=False, width=2.2)
    arrow(d, (x + w, y + h), (x + 3, y + h), width=2.2)
    d.text(((x + w + 22) * SC, (y + h / 2) * SC), label_text, font=F(23),
           fill=(70, 66, 60), anchor="lm")


def main():
    img = Image.new("RGB", (W * SC, H * SC), (255, 255, 255))
    d = ImageDraw.Draw(img)

    # 标题
    d.text((60 * SC, 40 * SC), "一次「分析」请求，经过四个角色", font=F(20, bold=True),
           fill=(200, 138, 84), anchor="lm")

    for a in ACTORS:
        header(d, a)
        x = a["x"]
        arrow(d, (x, LIFE_TOP), (x, LIFE_BOTTOM), dashed=True, head=False, width=1.6,
              color=(210, 204, 194))

    for src, dst, text, dashed, y in MSGS:
        if src == dst:
            selfcall(d, src, y, text)
            continue
        x1, x2 = X[src], X[dst]
        # 文字居中在两端之间
        mid = (x1 + x2) / 2
        d.text((mid * SC, (y - 20) * SC), text, font=F(23), fill=(60, 57, 52), anchor="mm")
        arrow(d, (x1 + (12 if x2 > x1 else -12), y), (x2 - (12 if x2 > x1 else -12), y),
              dashed=dashed, width=2.3, color=(120, 114, 104))

    # 底部说明
    note = "端侧模式：①–⑥ 全部在本机完成，L2 原文不出设备；只有 cloud_allow 才走 ②–⑤"
    tw = d.textlength(note, font=F(20)) / SC
    bx, by = 850, 930
    d.rounded_rectangle([(bx - tw / 2 - 24) * SC, (by - 26) * SC,
                         (bx + tw / 2 + 24) * SC, (by + 26) * SC],
                        radius=26 * SC, fill=(251, 246, 239), outline=(224, 161, 107), width=int(1.6 * SC))
    d.text((bx * SC, by * SC), note, font=F(20), fill=(120, 90, 60), anchor="mm")

    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "docs", "assets", "seq-analyze.png")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    img.save(out, "PNG", optimize=True)
    print("saved", out, img.size)


if __name__ == "__main__":
    main()
