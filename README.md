# 软创桌宠 · 「小伴」

一个面向老年人日常信息整理与反诈防护的 AI 桌面宠物（Windows 悬浮窗形态），配套一个「不侵入」的子女关怀通道。参赛原型，当前处于需求与设计阶段。

## 解决什么问题

老人的信息散落在微信、短信、相册截图和纸质通知里，看完就忘；诈骗电话找上门时又怕、又不好意思求助。子女想关心，往往只剩一句「吃了吗」，或者干脆装个摄像头，被一句「你监视我」顶回来。

小伴的做法：以桌宠形态常驻桌面角落，用「少一步」的交互把信息变成能办的卡片，在高风险时替老人挡一下，并给子女一条只看结论、不看数据的安心通道。

## 文档

| 文档 | 内容 |
|---|---|
| [产品需求文档（精简版）](docs/PRD.md) | 用户画像与痛点、三大场景流程、隐私与「不打扰」机制、指标与风险 |
| [产品需求文档 Word 版](docs/PRD.docx) | 同一份内容的排版稿，含封面与三张场景流程图 |
| [Midjourney 提示词](docs/midjourney-prompts.md) | 3D 桌宠的基准图 + 待机 / 思考 / 警报 / 温馨四条状态提示词 |

三张流程图的源码是 `docs/PRD.md` 里的 Mermaid 代码块，GitHub 与 VS Code 可直接渲染；Word 版中的图片由 `tools/make_flowcharts.py` 生成。

## 目录结构

```
.
├── README.md
├── docs/
│   ├── PRD.md                  # 需求文档（Mermaid 流程图）
│   ├── PRD.docx                # 排版稿
│   ├── midjourney-prompts.md   # 视觉提示词
│   └── assets/                 # 流程图 PNG
└── tools/
    ├── make_flowcharts.py      # 用 Pillow 绘制三张流程图
    └── build_docx.py           # 把 PRD.md 渲染成 PRD.docx
```

## 重新生成文档

需要 Python 3.10+、`python-docx` 与 `Pillow`：

```bash
python tools/make_flowcharts.py   # 生成 docs/assets/*.png
python tools/build_docx.py        # 生成 docs/PRD.docx
```

## 许可证

待补充（如 MIT / Apache-2.0）。
