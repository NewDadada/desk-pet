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
| [接口协议 V1.0](docs/API-Protocol.md) | AI 输出的 JSON 契约、Android 与后端的 HTTP / WebSocket 协议、完整 Mock |
| [接口协议 Word 版](docs/API-Protocol.docx) | 同一份协议的排版稿，含时序图与字段表 |
| [Midjourney 提示词](docs/midjourney-prompts.md) | 3D 桌宠的基准图 + 待机 / 思考 / 警报 / 温馨四条状态提示词 |

流程图与时序图的源码是 Markdown 里的 Mermaid 代码块，GitHub 与 VS Code 可直接渲染；Word 版中的图片由 `tools/make_flowcharts.py`、`tools/make_sequence.py` 生成。

## Android 端原型

`android/` 是老人端 Android 的第一个可运行原型（Kotlin）：常驻桌面悬浮窗、可拖动、松手边缘吸附、点击弹出半透明气泡卡片（暂用假数据）。权限配置与常见报错排查见 [android/README.md](android/README.md)。

## 后端原型（FastAPI）

`backend/` 是按 V1.0 协议落地的后端原型：接收文本 / 截图 Base64 先落 SQLite，再用 Mock AI 返回协议 JSON；反诈预警通过 WebSocket 主动推送到绑定的老人端 / 子女端，支持 ack、心跳与断线补拉。

```bash
cd backend
pip install -r requirements.txt
python run.py
# Swagger: http://127.0.0.1:8000/docs
```

接口说明、curl 示例、Android 接入片段见 [backend/README.md](backend/README.md)。

## 目录结构

```
.
├── README.md
├── android/                    # 老人端 Android 原型（Kotlin + WindowManager）
│   ├── app/src/main/           # Manifest、Kotlin 源码与资源
│   └── README.md               # 权限配置 / 报错排查手册
├── backend/                    # 后端与多端协同原型（FastAPI + SQLite）
│   ├── app/                    # 路由、WS 管理、Mock AI、协议解析
│   ├── tests/                  # 接口 / WebSocket 测试
│   ├── tools/                  # WS 演示客户端
│   └── README.md               # 启动、接口示例、Android 接入
├── docs/
│   ├── PRD.md                  # 需求文档（Mermaid 流程图）
│   ├── PRD.docx                # 排版稿
│   ├── API-Protocol.md         # 前后端与 AI 模块的数据协议
│   ├── API-Protocol.docx       # 排版稿
│   ├── midjourney-prompts.md   # 视觉提示词
│   └── assets/                 # 流程图与时序图 PNG
└── tools/
    ├── make_flowcharts.py      # 绘制三张场景流程图
    ├── make_sequence.py        # 绘制接口时序图
    └── build_docx.py           # 把 Markdown 渲染成 DOCX
```

## 重新生成文档

需要 Python 3.10+、`python-docx` 与 `Pillow`：

```bash
python tools/make_flowcharts.py    # 生成 docs/assets/flow-*.png
python tools/make_sequence.py      # 生成 docs/assets/seq-analyze.png
python tools/build_docx.py         # 默认渲染 docs/PRD.md
python tools/build_docx.py docs/API-Protocol.md docs/API-Protocol.docx
```

## 许可证

待补充（如 MIT / Apache-2.0）。
