# -*- coding: utf-8 -*-
"""生成 PRD 中的三张用户流程图（PNG，2x 超采样）。

依赖：Pillow（由 DSH 运行时提供）。中文字体使用 Windows 自带微软雅黑。
"""
import os
from PIL import Image, ImageDraw, ImageFont, ImageFilter

SC = 2  # 超采样倍率

FONT_R = "C:/Windows/Fonts/msyh.ttc"
FONT_B = "C:/Windows/Fonts/msyhbd.ttc"

INK      = (38, 38, 46)
MUTED    = (110, 106, 99)
LINE     = (156, 150, 140)
SHADOW   = (231, 226, 216)
BORDER   = (226, 221, 212)
PAPER    = (255, 255, 255)
TITLE    = (32, 32, 38)

ACTORS = {
    "老人":   {"fill": (253, 238, 227), "text": (176, 84, 30)},
    "端侧AI": {"fill": (229, 242, 240), "text": (34, 94, 89)},
    "子女":   {"fill": (236, 238, 248), "text": (78, 90, 150)},
    "桌宠":   {"fill": (253, 238, 227), "text": (176, 84, 30)},
}

KINDS = {
    "start": {"fill": (46, 44, 51),  "border": (46, 44, 51),  "text": (255, 255, 255), "sub": (216, 212, 205)},
    "step":  {"fill": (255, 255, 255), "border": BORDER,       "text": INK,             "sub": MUTED},
    "decision": {"fill": (255, 248, 236), "border": (232, 164, 92), "text": INK,         "sub": (150, 112, 66)},
    "risk":  {"fill": (253, 236, 234), "border": (217, 72, 59),  "text": INK,             "sub": (150, 60, 52)},
    "end":   {"fill": (231, 244, 236), "border": (76, 154, 106), "text": INK,             "sub": (58, 112, 80)},
    "silent": {"fill": (245, 243, 238), "border": (201, 196, 186), "text": (120, 116, 108), "sub": (140, 136, 128)},
}

COL = {"main": (110, 860), "branch": (1020, 540)}
PITCH = 198
HEADER = 168
ROW0 = 150
W_CANVAS = 1640


def F(size, bold=False):
    return ImageFont.truetype(FONT_B if bold else FONT_R, int(size * SC))


def wrap(draw, text, font, maxw):
    lines, cur = [], ""
    for ch in text:
        if ch == "\n":
            lines.append(cur)
            cur = ""
            continue
        if draw.textlength(cur + ch, font=font) <= maxw:
            cur += ch
        else:
            lines.append(cur)
            cur = ch
    if cur:
        lines.append(cur)
    return lines


class Node:
    def __init__(self, nid, row, col, text, sub="", actor="", kind="step"):
        self.id, self.row, self.col = nid, row, col
        self.text, self.sub, self.actor, self.kind = text, sub, actor, kind
        self.x0, self.w = COL[col]
        self.y0 = ROW0 + row * PITCH
        self.h = 0
        self.lines, self.sub_lines = [], []


def layout(draw, nodes, pad=26):
    for n in nodes:
        maxw = (n.w - pad * 2 - 12) * SC
        fsize, sub_size = 31, 24
        while True:
            f_main = F(fsize, bold=(n.kind in ("start", "end") or n.kind == "decision"))
            n.lines = wrap(draw, n.text, f_main, maxw)
            if len(n.lines) <= 2 or fsize <= 24:
                break
            fsize -= 2
        n.fsize = fsize
        n.sub_lines = []
        if n.sub:
            f_sub = F(sub_size)
            n.sub_lines = wrap(draw, n.sub, f_sub, maxw)
            while len(n.sub_lines) > 2 and sub_size > 19:
                sub_size -= 1
                f_sub = F(sub_size)
                n.sub_lines = wrap(draw, n.sub, f_sub, maxw)
        n.sub_size = sub_size
        lh = fsize * 1.42
        slh = sub_size * 1.45
        top_pad = 22 + (28 if n.actor else 0)
        n.h = max(104, top_pad + len(n.lines) * lh + (len(n.sub_lines) * slh + 8 if n.sub_lines else 0) + 18)
        # 垂直位置：让同一行节点以中心对其
    rows = {}
    for n in nodes:
        rows.setdefault(n.row, []).append(n)
    for row, group in rows.items():
        maxh = max(g.h for g in group)
        for n in group:
            n.y0 = ROW0 + row * PITCH + (maxh - n.h) / 2


def draw_node(base, d, n):
    x, y, w, h = n.x0 * SC, n.y0 * SC, n.w * SC, n.h * SC
    style = KINDS[n.kind]
    radius = min(h / 2, 26 * SC)
    box = [x, y, x + w, y + h]

    d.rounded_rectangle(box, radius=radius, fill=style["fill"],
                        outline=style["border"],
                        width=int(2.0 * SC) if n.kind != "step" else int(1.5 * SC))

    # 左侧语义色条
    if n.kind in ("decision", "risk"):
        bar = [x + 2 * SC, y + radius * 0.9, x + 8 * SC, y + h - radius * 0.9]
        d.rounded_rectangle(bar, radius=3 * SC, fill=style["border"])

    cx = x + w / 2
    cy = y + h / 2
    lh = n.fsize * 1.42 * SC
    slh = n.sub_size * 1.45 * SC
    total = len(n.lines) * lh + (len(n.sub_lines) * slh + 6 * SC if n.sub_lines else 0)

    # actor 徽标
    if n.actor:
        a = ACTORS[n.actor]
        f = F(19.5, bold=True)
        tw = d.textlength(n.actor, font=f)
        bx, by = x + 22 * SC, y + 14 * SC
        d.rounded_rectangle([bx, by, bx + tw + 24 * SC, by + 30 * SC], radius=15 * SC, fill=a["fill"])
        d.text((bx + 12 * SC, by + 15 * SC), n.actor, font=f, fill=a["text"], anchor="lm")
        cy += 12 * SC

    top = cy - total / 2
    f_main = F(n.fsize, bold=(n.kind in ("start", "end", "decision")))
    for ln in n.lines:
        d.text((cx, top), ln, font=f_main, fill=style["text"], anchor="ma")
        top += lh
    if n.sub_lines:
        f_sub = F(n.sub_size)
        top += 6 * SC
        for ln in n.sub_lines:
            d.text((cx, top), ln, font=f_sub, fill=style["sub"], anchor="ma")
            top += slh


def arrow(d, p1, p2, color=LINE, width=2.4, dashed=False, head=True):
    x1, y1 = p1[0] * SC, p1[1] * SC
    x2, y2 = p2[0] * SC, p2[1] * SC
    lw = int(width * SC)
    if head:
        # 缩短线身，给箭头留位
        import math
        ang = math.atan2(y2 - y1, x2 - x1)
        L = 12
        ex, ey = x2 - math.cos(ang) * L, y2 - math.sin(ang) * L
    else:
        ang = 0
        ex, ey = x2, y2
    if dashed:
        # 手绘虚线
        import math
        total = math.hypot(ex - x1, ey - y1)
        if total == 0:
            return
        step, on = 11 * SC, 7 * SC
        t = 0
        while t < total:
            a = (x1 + (ex - x1) * t / total, y1 + (ey - y1) * t / total)
            t2 = min(t + on, total)
            b = (x1 + (ex - x1) * t2 / total, y1 + (ey - y1) * t2 / total)
            d.line([a, b], fill=color, width=lw)
            t += step
    else:
        d.line([(x1, y1), (ex, ey)], fill=color, width=lw)
    if head:
        import math
        hw, hl = 7.2 * SC, 14 * SC
        bx, by = x2 - math.cos(ang) * hl, y2 - math.sin(ang) * hl
        nx, ny = -math.sin(ang), math.cos(ang)
        pts = [(x2, y2), (bx + nx * hw, by + ny * hw), (bx - nx * hw, by - ny * hw)]
        d.polygon(pts, fill=color)


def label(d, text, x, y, color=MUTED, size=20, bold=True, bg=(255, 255, 255)):
    f = F(size, bold=bold)
    tw = d.textlength(text, font=f)
    d.rounded_rectangle([x * SC - tw / 2 - 8 * SC, y * SC - 15 * SC,
                         x * SC + tw / 2 + 8 * SC, y * SC + 15 * SC],
                        radius=8 * SC, fill=bg)
    d.text((x * SC, y * SC), text, font=f, fill=color, anchor="mm")


def connect(d, a, b, text=None, dashed=False, tpos=0.5):
    """同列：竖线；跨列：折线。"""
    if a.col == b.col:
        p1 = (a.x0 + a.w / 2, a.y0 + a.h)
        p2 = (b.x0 + b.w / 2, b.y0)
        arrow(d, p1, p2, dashed=dashed)
        if text:
            label(d, text, p1[0] + 34, (p1[1] + p2[1]) / 2)
    else:
        right = b.x0 > a.x0 + a.w / 2
        p1 = (a.x0 + a.w, a.y0 + a.h / 2) if right else (a.x0, a.y0 + a.h / 2)
        p2 = (b.x0, b.y0 + b.h / 2) if right else (b.x0 + b.w, b.y0 + b.h / 2)
        mx = (p1[0] + p2[0]) / 2
        pts = [p1, (mx, p1[1]), (mx, p2[1]), p2]
        for i in range(len(pts) - 1):
            last = i == len(pts) - 2
            if dashed:
                arrow(d, pts[i], pts[i + 1], dashed=True, head=False)
                if last:
                    arrow(d, pts[i], pts[i + 1], dashed=False, head=True)
            else:
                arrow(d, pts[i], pts[i + 1], head=last)
        if text:
            label(d, text, p1[0] + 30, p1[1] - 26)


def legend(d, y, note):
    f = F(21)
    x = 110
    for label, actor in (("老人", "老人"), ("桌宠 / 端侧AI", "端侧AI"), ("子女", "子女")):
        a = ACTORS[actor]
        tw = d.textlength(label, font=f) / SC
        d.rounded_rectangle([x * SC, (y - 15) * SC, (x + tw + 22) * SC, (y + 15) * SC],
                            radius=15 * SC, fill=a["fill"])
        d.text((x * SC + 11 * SC, y * SC), label, font=f, fill=a["text"], anchor="lm")
        x += tw + 46
    arrow(d, (x + 2, y), (x + 46, y), width=2.2)
    d.text(((x + 58) * SC, y * SC), "主动介入", font=f, fill=MUTED, anchor="lm")
    x += 58 + d.textlength("主动介入", font=f) / SC + 40
    arrow(d, (x + 2, y), (x + 46, y), width=2.2, dashed=True)
    d.text(((x + 58) * SC, y * SC), "静默 / 不打扰路径", font=f, fill=MUTED, anchor="lm")
    if note:
        d.text((W_CANVAS / 2 * SC, (y + 50) * SC), note, font=F(20), fill=(150, 146, 138), anchor="ma")


def render(path, title, kicker, nodes, edges, note=""):
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    layout(probe, nodes)

    max_row = max(n.row for n in nodes)
    bottom = max(n.y0 + n.h for n in nodes)
    height = int(bottom + 210)

    img = Image.new("RGB", (W_CANVAS * SC, height * SC), PAPER)
    d = ImageDraw.Draw(img)

    # 标题
    d.text((96 * SC, 52 * SC), kicker, font=F(21, bold=True), fill=(200, 138, 84), anchor="lm")
    d.text((96 * SC, 96 * SC), title, font=F(35, bold=True), fill=TITLE, anchor="lm")
    d.line([(96 * SC, 132 * SC), ((W_CANVAS - 96) * SC, 132 * SC)],
           fill=(236, 232, 224), width=int(1.4 * SC))

    for n in nodes:
        draw_node(img, d, n)
    for a, b, txt, dashed, tpos in edges:
        connect(d, a, b, text=txt, dashed=dashed)

    d.line([(96 * SC, (height - 148) * SC), ((W_CANVAS - 96) * SC, (height - 148) * SC)],
           fill=(238, 234, 226), width=int(1.2 * SC))
    legend(d, height - 96, note)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "PNG", optimize=True)
    print("saved", path, img.size)


# ---------------------------------------------------------------- 场景一
def scene_info():
    N = lambda **kw: Node(**kw)
    s0 = N(nid="s0", row=0, col="main", kind="start", actor="老人",
           text="每天的信息都散在微信、短信、相册截图和纸质通知里")
    n1 = N(nid="n1", row=1, col="main", actor="端侧AI",
           text="桌宠在桌面角落待机，按授权读取通知与剪贴板",
           sub="不读聊天记录，不截屏，不碰通讯录")
    n2 = N(nid="n2", row=2, col="main", kind="decision", actor="端侧AI",
           text="这条信息能变成一件「要办的事」吗？")
    nb = N(nid="nb", row=2.6, col="branch", kind="silent",
           text="静默丢弃：不提示、不入库")
    n3 = N(nid="n3", row=3, col="main", actor="桌宠",
           text="气泡轻提示：「周五 9 点体检，要我记下吗？」",
           sub="8 秒无操作自动收起，不追着问第二遍")
    n4 = N(nid="n4", row=4, col="main", actor="老人",
           text="老人点「记一下」→ 端侧抽取字段",
           sub="时间 / 地点 / 事项 / 截止日，不上传原文")
    n5 = N(nid="n5", row=5, col="main", actor="端侧AI",
           text="生成待办卡片，放进「桌面收纳册」",
           sub="可语音问：「我这周还有啥事？」")
    n6 = N(nid="n6", row=6, col="main", actor="端侧AI",
           text="到期提醒：提前 1 天、当天各 1 次",
           sub="频率与时段由老人或子女设定")
    n7 = N(nid="n7", row=7, col="main", kind="end", actor="老人",
           text="办完打勾，或一键转发给子女 → 闭环")
    nodes = [s0, n1, n2, nb, n3, n4, n5, n6, n7]
    E = [
        (s0, n1, None, False, 0.5), (n1, n2, None, False, 0.5),
        (n2, n3, "是", False, 0.5), (n2, nb, "否", True, 0.5),
        (n3, n4, None, False, 0.5), (n4, n5, None, False, 0.5),
        (n5, n6, None, False, 0.5), (n6, n7, None, False, 0.5),
    ]
    render("docs/assets/flow-1-info.png",
           "信息整理：把「散落的一句话」变成「到期能办的卡片」",
           "场景一 / 用户流程", nodes, E,
           note="关键取舍：识别不了的，一律不打扰；宁可漏记，不可乱猜。")


# ---------------------------------------------------------------- 场景二
def scene_fraud():
    N = lambda **kw: Node(**kw)
    s0 = N(nid="s0", row=0, col="main", kind="start", actor="老人",
           text="陌生来电响起 / 短信里带链接 / 对方要求共享屏幕")
    n1 = N(nid="n1", row=1, col="main", actor="端侧AI",
           text="端侧风险打分：号码库 + 话术特征 + 高危动作",
           sub="转账、共享屏幕、索要验证码、陌生链接")
    n2 = N(nid="n2", row=2, col="main", kind="decision", actor="端侧AI",
           text="是不是高风险？")
    nb = N(nid="nb", row=2.6, col="branch", kind="silent",
           text="低风险只记录；中风险桌宠靠近，不弹窗")
    n3 = N(nid="n3", row=3, col="main", kind="risk", actor="桌宠",
           text="强打断：桌宠跳到屏幕中间，大字号 + 语音「先别转」",
           sub="不点链接 / 不共享屏幕 / 不给验证码")
    n4 = N(nid="n4", row=4, col="main", kind="risk", actor="老人",
           text="三个大按钮：打 96110 / 呼叫子女 / 进入 10 分钟冷静期")
    n5 = N(nid="n5", row=5, col="main", actor="子女",
           text="子女收到脱敏告警：只有「疑似诈骗 + 时间」",
           sub="没有通话录音，没有短信原文，没有位置")
    n6 = N(nid="n6", row=6, col="main", actor="子女",
           text="子女回拨、远程陪着老人把流程走完")
    n7 = N(nid="n7", row=7, col="main", kind="end", actor="桌宠",
           text="事件归档；24 小时内只回访 1 次，不反复说教")
    nodes = [s0, n1, n2, nb, n3, n4, n5, n6, n7]
    E = [
        (s0, n1, None, False, 0.5), (n1, n2, None, False, 0.5),
        (n2, n3, "是", False, 0.5), (n2, nb, "否", True, 0.5),
        (n3, n4, None, False, 0.5), (n4, n5, None, False, 0.5),
        (n5, n6, None, False, 0.5), (n6, n7, None, False, 0.5),
    ]
    render("docs/assets/flow-2-fraud.png",
           "反诈拦截：从「可疑」到「有人陪着处理」",
           "场景二 / 用户流程", nodes, E,
           note="关键取舍：只有高风险才打断；准确率优先于召回率，宁可少拦，不可误扰。")


# ---------------------------------------------------------------- 场景三
def scene_care():
    N = lambda **kw: Node(**kw)
    s0 = N(nid="s0", row=0, col="main", kind="start", actor="子女",
           text="子女用手机扫一下，绑定「爸妈的桌宠」")
    n1 = N(nid="n1", row=1, col="main", actor="子女",
           text="设定关怀项、免打扰时段、提醒频率",
           sub="吃药 / 血压 / 天气 / 生日，全部可关")
    n2 = N(nid="n2", row=2, col="main", actor="端侧AI",
           text="桌宠每天汇总「今日小结」：完成 / 未响应 / 风险",
           sub="只统计老人授权的行为，不做内容监控")
    n3 = N(nid="n3", row=3, col="main", kind="decision", actor="子女",
           text="有需要子女知道的异常吗？")
    nb = N(nid="nb", row=3.6, col="branch", kind="silent",
           text="每周 1 次「安心日报」，可查不推送")
    n4 = N(nid="n4", row=4, col="main", kind="risk", actor="子女",
           text="即时推送给子女，并给出 1 个具体建议动作",
           sub="回拨 / 提醒吃药 / 联系邻居上门")
    n5 = N(nid="n5", row=5, col="main", actor="老人",
           text="老人这头：桌宠陪着聊两句，一键「找孩子」",
           sub="关怀落在老人身上，不是落在监控面板上")
    n6 = N(nid="n6", row=6, col="main", kind="end", actor="子女",
           text="子女点「已联系」，事件闭环，不再重复提醒")
    nodes = [s0, n1, n2, n3, nb, n4, n5, n6]
    E = [
        (s0, n1, None, False, 0.5), (n1, n2, None, False, 0.5),
        (n2, n3, None, False, 0.5), (n3, n4, "是", False, 0.5),
        (n3, nb, "否", True, 0.5), (n4, n5, None, False, 0.5),
        (n5, n6, None, False, 0.5),
    ]
    render("docs/assets/flow-3-care.png",
           "子女关怀：把「监控感」换成「有回应的小事」",
           "场景三 / 用户流程", nodes, E,
           note="关键取舍：默认「安静」，子女看到的是结论和动作，不是原始数据。")


if __name__ == "__main__":
    scene_info()
    scene_fraud()
    scene_care()
