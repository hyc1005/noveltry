# Novel Engine 入门视频

本目录包含一支约 6 分 44 秒的中文入门教程，使用 Windows 中文语音、烧录中文字幕、720p 终端动画和流程演示。

## 直接观看

- 用浏览器打开 [index.html](index.html)
- 或播放 [novel-engine-getting-started.mp4](novel-engine-getting-started.mp4)
- 外挂字幕：[getting-started.zh-CN.srt](getting-started.zh-CN.srt)
- 章节时间轴：[chapters.txt](chapters.txt)

视频使用离线假 Provider 演示命令，不会调用真实付费模型。正式创作请按照主 [README](../README.md) 配置 API Key。

## 内容章节

1. 欢迎与学习目标
2. 准备工作
3. 安装引擎
4. 创建小说项目与 Git
5. 模型路由与创作边界
6. 核心章节流水线
7. 生成第一章
8. 证据链审计与去 AI 味
9. 人工修订
10. 提交、状态、检索与费用
11. 离线演示
12. 下一步建议

## 重新渲染

渲染器依赖 Windows 中文字体 `msyh.ttc`、`msyhbd.ttc`、`consola.ttf`，以及 Windows TTS 语音 `Microsoft Huihui Desktop`。其他平台需先修改字体和语音配置。

```powershell
python -m pip install -e ".[video]"
python tutorial/render_tutorial.py
```

输出：

- `novel-engine-getting-started.mp4`
- `getting-started.zh-CN.srt`
- `chapters.txt`
- `poster.png`
- `index.html`

只预览单个场景：

```powershell
python tutorial/render_tutorial.py --only install
```

预览文件写入 `preview-install.mp4`，完整渲染的中间文件写入 `build/`。这些中间文件已加入 `.gitignore`。
