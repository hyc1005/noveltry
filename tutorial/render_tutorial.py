from __future__ import annotations

import argparse
import math
import re
import shutil
import subprocess
import wave
from functools import lru_cache
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw, ImageFont

from content import SCENES


ROOT = Path(__file__).resolve().parents[1]
TUTORIAL_DIR = ROOT / "tutorial"
BUILD_DIR = TUTORIAL_DIR / "build"
AUDIO_DIR = BUILD_DIR / "audio"
VIDEO_DIR = BUILD_DIR / "video"
OUTPUT_VIDEO = TUTORIAL_DIR / "novel-engine-getting-started.mp4"
OUTPUT_SRT = TUTORIAL_DIR / "getting-started.zh-CN.srt"
OUTPUT_CHAPTERS = TUTORIAL_DIR / "chapters.txt"
OUTPUT_POSTER = TUTORIAL_DIR / "poster.png"

WIDTH = 1280
HEIGHT = 720
FPS = 24
FONT_CN = Path("C:/Windows/Fonts/msyh.ttc")
FONT_CN_BOLD = Path("C:/Windows/Fonts/msyhbd.ttc")
FONT_MONO = Path("C:/Windows/Fonts/consola.ttf")

BG_TOP = (8, 13, 28)
BG_BOTTOM = (15, 23, 43)
PANEL = (19, 29, 51)
PANEL_2 = (24, 36, 61)
TERMINAL = (7, 11, 20)
TEXT = (241, 245, 249)
MUTED = (148, 163, 184)
ACCENT = (110, 231, 183)
ACCENT_2 = (139, 92, 246)
BLUE = (96, 165, 250)
AMBER = (251, 191, 36)
RED = (248, 113, 113)
BORDER = (42, 55, 78)


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def ease_out(value: float) -> float:
    value = clamp(value)
    return 1 - (1 - value) ** 3


@lru_cache(maxsize=None)
def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_MONO if mono else (FONT_CN_BOLD if bold else FONT_CN)
    return ImageFont.truetype(str(path), size=size)


def wrap_text(text: str, text_font: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph:
            lines.append("")
            continue
        current = ""
        for char in paragraph:
            candidate = current + char
            if current and text_font.getlength(candidate) > max_width:
                lines.append(current)
                current = char
            else:
                current = candidate
        if current:
            lines.append(current)
    return lines


def draw_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    xy: tuple[int, int],
    max_width: int,
    text_font: ImageFont.FreeTypeFont,
    fill: tuple[int, int, int],
    line_gap: int = 8,
    max_lines: int | None = None,
) -> int:
    x, y = xy
    lines = wrap_text(text, text_font, max_width)
    if max_lines is not None:
        lines = lines[:max_lines]
    line_height = text_font.size + line_gap
    for line in lines:
        draw.text((x, y), line, font=text_font, fill=fill)
        y += line_height
    return y


def split_sentences(text: str) -> list[str]:
    parts = [part.strip() for part in re.split(r"(?<=[。！？；])", text) if part.strip()]
    return parts or [text]


def timestamp(seconds: float) -> str:
    milliseconds = int(round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{milliseconds:03d}"


@lru_cache(maxsize=1)
def background() -> Image.Image:
    image = Image.new("RGB", (WIDTH, HEIGHT), BG_TOP)
    draw = ImageDraw.Draw(image)
    for y in range(HEIGHT):
        ratio = y / (HEIGHT - 1)
        color = tuple(int(BG_TOP[i] * (1 - ratio) + BG_BOTTOM[i] * ratio) for i in range(3))
        draw.line((0, y, WIDTH, y), fill=color)
    draw.ellipse((920, -220, 1450, 310), fill=(24, 34, 61))
    draw.ellipse((-260, 480, 360, 1100), fill=(17, 29, 49))
    draw.arc((930, -190, 1430, 310), 70, 250, fill=(47, 62, 91), width=2)
    return image


def draw_brand(draw: ImageDraw.ImageDraw, scene_index: int, total: int) -> None:
    draw.rounded_rectangle((52, 30, 92, 70), radius=12, fill=ACCENT)
    draw.text((63, 35), "N", font=font(26, bold=True, mono=True), fill=(8, 20, 24))
    draw.text((108, 34), "NOVEL ENGINE", font=font(22, bold=True, mono=True), fill=TEXT)
    draw.text((108, 60), "LOCAL-FIRST NOVEL WRITING", font=font(11, mono=True), fill=MUTED)
    counter = f"{scene_index + 1:02d} / {total:02d}"
    draw.text((WIDTH - 84, 42), counter, anchor="ra", font=font(16, mono=True), fill=MUTED)


def draw_header(draw: ImageDraw.ImageDraw, scene: dict) -> None:
    draw.text((54, 96), scene["kicker"], font=font(17, bold=True), fill=ACCENT)
    draw.text((52, 126), scene["title"], font=font(36, bold=True), fill=TEXT)


def draw_tip(draw: ImageDraw.ImageDraw, text: str) -> None:
    draw.rounded_rectangle((54, 588, WIDTH - 54, 632), radius=12, fill=(31, 45, 55), outline=(52, 211, 153), width=1)
    draw.text((72, 598), "提示", font=font(16, bold=True), fill=ACCENT)
    draw.text((122, 597), text, font=font(17), fill=(209, 250, 229))


def draw_subtitle(draw: ImageDraw.ImageDraw, sentence: str) -> None:
    draw.rounded_rectangle((34, 648, WIDTH - 34, 708), radius=14, fill=(5, 9, 17), outline=(31, 41, 61), width=1)
    lines = wrap_text(sentence, font(21), WIDTH - 120)[:2]
    total_height = len(lines) * 29
    y = 678 - total_height // 2
    for line in lines:
        draw.text((WIDTH // 2, y), line, anchor="ma", font=font(21), fill=TEXT)
        y += 29


def draw_progress(draw: ImageDraw.ImageDraw, progress: float) -> None:
    draw.rectangle((0, HEIGHT - 5, WIDTH, HEIGHT), fill=(20, 28, 44))
    draw.rectangle((0, HEIGHT - 5, int(WIDTH * clamp(progress)), HEIGHT), fill=ACCENT)


def terminal_window(
    draw: ImageDraw.ImageDraw,
    commands: list[str],
    outputs: list[str],
    time_value: float,
    duration: float,
    box: tuple[int, int, int, int] = (54, 194, 874, 566),
) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=18, fill=TERMINAL, outline=BORDER, width=2)
    draw.rounded_rectangle((x1 + 1, y1 + 1, x2 - 1, y1 + 42), radius=17, fill=(18, 26, 43))
    draw.rectangle((x1 + 1, y1 + 25, x2 - 1, y1 + 42), fill=(18, 26, 43))
    for index, color in enumerate((RED, AMBER, ACCENT)):
        draw.ellipse((x1 + 18 + index * 22, y1 + 15, x1 + 30 + index * 22, y1 + 27), fill=color)
    draw.text((x1 + 96, y1 + 11), "PowerShell · novel project", font=font(14, mono=True), fill=MUTED)

    total_chars = sum(len(command) for command in commands)
    typing = ease_out((time_value - 0.7) / max(1.0, duration * 0.42))
    budget = int(total_chars * typing)
    y = y1 + 62
    command_font = font(17, mono=True)
    for command in commands:
        visible = command[: max(0, budget)]
        prompt = "PS> "
        draw.text((x1 + 20, y), prompt, font=command_font, fill=ACCENT)
        draw.text((x1 + 62, y), visible, font=command_font, fill=(226, 232, 240))
        if budget < len(command):
            cursor_x = x1 + 62 + int(command_font.getlength(visible))
            if int(time_value * 2) % 2 == 0:
                draw.rectangle((cursor_x + 2, y + 2, cursor_x + 10, y + 21), fill=ACCENT)
            break
        budget -= len(command)
        y += 30

    output_start = y1 + 76 + len(commands) * 30
    output_progress = clamp((time_value - duration * 0.52) / max(1.0, duration * 0.18))
    visible_outputs = int(len(outputs) * output_progress + 0.999)
    for index, output in enumerate(outputs[:visible_outputs]):
        color = MUTED if index == 0 else (ACCENT if "ok" in output or "commit" in output else (189, 199, 216))
        draw.text((x1 + 22, output_start + index * 30), output, font=font(17), fill=color)


def draw_side_panel(draw: ImageDraw.ImageDraw, title: str, lines: list[str], tip: str) -> None:
    draw.rounded_rectangle((900, 194, 1226, 566), radius=18, fill=PANEL, outline=BORDER, width=2)
    draw.text((924, 218), title, font=font(21, bold=True), fill=TEXT)
    y = 260
    for index, line in enumerate(lines, 1):
        draw.ellipse((924, y + 4, 948, y + 28), fill=(38, 61, 79))
        draw.text((936, y + 6), str(index), anchor="ma", font=font(14, bold=True), fill=ACCENT)
        y = draw_wrapped(draw, line, (960, y), 238, font(17), (203, 213, 225), 5) + 16
    draw.rounded_rectangle((918, 472, 1208, 546), radius=12, fill=(31, 45, 55), outline=(52, 211, 153), width=1)
    draw.text((934, 484), "本步重点", font=font(14, bold=True), fill=ACCENT)
    draw_wrapped(draw, tip, (934, 508), 256, font(15), (209, 250, 229), 3, max_lines=2)


def draw_title_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float) -> None:
    draw.text((54, 138), scene["kicker"], font=font(18, bold=True), fill=ACCENT)
    title_font = font(56, bold=True)
    draw.text((52, 202), scene["title"], font=title_font, fill=TEXT)
    draw.text((56, 286), scene["subtitle"], font=font(24), fill=MUTED)
    draw.line((56, 344, 1224, 344), fill=BORDER, width=2)
    chip_y = 392
    for index, chip in enumerate(scene.get("chips", [])):
        text_font = font(18, bold=True)
        width = int(text_font.getlength(chip)) + 42
        x = 56 + index * 292
        draw.rounded_rectangle((x, chip_y, x + width, chip_y + 52), radius=14, fill=PANEL_2, outline=BORDER, width=1)
        draw.text((x + 21, chip_y + 13), chip, font=text_font, fill=ACCENT if index % 2 == 0 else BLUE)
    draw.text((56, 500), "从章节合同到原子提交，始终由作者掌控。", font=font(22), fill=(203, 213, 225))
    draw.text((56, 540), "本教程使用离线假 Provider 演示命令，真实创作请配置 API Key。", font=font(17), fill=MUTED)


def draw_bullets_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float) -> None:
    draw_header(draw, scene)
    cards = scene["bullets"]
    for index, (title, description) in enumerate(cards):
        col = index % 2
        row = index // 2
        x = 54 + col * 596
        y = 198 + row * 184
        reveal = ease_out((time_value - 0.35 - index * 0.18) / 0.7)
        offset = int((1 - reveal) * 24)
        draw.rounded_rectangle((x, y + offset, x + 572, y + 158 + offset), radius=18, fill=PANEL, outline=BORDER, width=2)
        draw.ellipse((x + 22, y + 24 + offset, x + 70, y + 72 + offset), fill=(34, 61, 73))
        draw.text((x + 46, y + 35 + offset), f"{index + 1:02d}", anchor="ma", font=font(18, bold=True, mono=True), fill=ACCENT)
        draw.text((x + 88, y + 24 + offset), title, font=font(23, bold=True), fill=TEXT)
        draw_wrapped(draw, description, (x + 88, y + 66 + offset), 452, font(18), MUTED, 5, max_lines=2)


def draw_terminal_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float, duration: float) -> None:
    draw_header(draw, scene)
    terminal_window(draw, scene["commands"], scene.get("outputs", []), time_value, duration)
    focus = scene.get(
        "focus",
        ["逐条执行，观察返回结果", "失败时停止，保留运行现场", "不要跳过人工审阅与批准"],
    )
    draw_side_panel(draw, "操作要点", focus, scene["tip"])


def draw_split_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float, duration: float) -> None:
    draw_header(draw, scene)
    terminal_window(draw, scene["commands"], ["Keys are read from environment"], time_value, duration, (54, 194, 590, 520))
    x = 626
    for index, (name, description) in enumerate(scene["files"]):
        y = 194 + index * 78
        draw.rounded_rectangle((x, y, 1226, y + 66), radius=14, fill=PANEL, outline=BORDER, width=1)
        draw.text((x + 18, y + 10), name, font=font(16, bold=True, mono=True), fill=ACCENT)
        draw_wrapped(draw, description, (x + 18, y + 34), 560, font(15), MUTED, 2, max_lines=1)
    draw.rounded_rectangle((626, 518, 1226, 566), radius=12, fill=(31, 45, 55), outline=(52, 211, 153), width=1)
    draw.text((644, 530), "安全：Key 只放环境变量，不写文件、不进日志。", font=font(15), fill=(209, 250, 229))


def draw_flow_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float, duration: float) -> None:
    draw_header(draw, scene)
    steps = scene["steps"]
    labels = scene["labels"]
    active = int(clamp((time_value - 1.0) / max(1.0, duration - 2.0)) * len(steps))
    active = min(active, len(steps) - 1)
    positions = []
    for index in range(4):
        positions.append((54 + index * 296, 210))
    for index in range(3):
        positions.append((202 + index * 296, 390))
    for index, ((x, y), step, label) in enumerate(zip(positions, steps, labels)):
        selected = index == active
        fill = (30, 58, 65) if selected else PANEL
        outline = ACCENT if selected else BORDER
        draw.rounded_rectangle((x, y, x + 260, y + 126), radius=18, fill=fill, outline=outline, width=3 if selected else 2)
        draw.text((x + 20, y + 18), f"{index + 1:02d}", font=font(15, bold=True, mono=True), fill=ACCENT if selected else MUTED)
        draw.text((x + 20, y + 48), step, font=font(27, bold=True, mono=True), fill=TEXT)
        draw.text((x + 20, y + 88), label, font=font(18), fill=ACCENT if selected else MUTED)
        if index < 3:
            draw.line((x + 264, y + 63, x + 288, y + 63), fill=BORDER, width=3)
            draw.polygon([(x + 288, y + 63), (x + 280, y + 57), (x + 280, y + 69)], fill=BORDER)
    draw.line((332, 342, 332, 382), fill=BORDER, width=3)
    draw.polygon([(332, 386), (326, 376), (338, 376)], fill=BORDER)
    for index in range(2):
        x = 202 + index * 296
        draw.line((x + 264, 453, x + 288, 453), fill=BORDER, width=3)
        draw.polygon([(x + 288, 453), (x + 280, 447), (x + 280, 459)], fill=BORDER)


def draw_warning_scene(draw: ImageDraw.ImageDraw, scene: dict, time_value: float, duration: float) -> None:
    draw_header(draw, scene)
    terminal_window(draw, scene["commands"], ["offline provider enabled", "network calls: 0"], time_value, duration, (54, 194, 1226, 350))
    for index, (title, description) in enumerate(scene["warnings"]):
        x = 54 + index * 396
        draw.rounded_rectangle((x, 378, x + 372, 558), radius=18, fill=PANEL, outline=BORDER, width=2)
        draw.ellipse((x + 22, 400, x + 62, 440), fill=(69, 55, 31))
        draw.text((x + 42, 407), "!", anchor="ma", font=font(22, bold=True), fill=AMBER)
        draw.text((x + 78, 402), title, font=font(21, bold=True), fill=TEXT)
        draw_wrapped(draw, description, (x + 24, 462), 322, font(17), MUTED, 5, max_lines=3)


def render_scene(scene: dict, scene_index: int, total: int, time_value: float, duration: float, audio_duration: float) -> Image.Image:
    image = background().copy()
    draw = ImageDraw.Draw(image)
    draw_brand(draw, scene_index, total)
    scene_type = scene["type"]
    if scene_type == "title":
        draw_title_scene(draw, scene, time_value)
    elif scene_type == "bullets":
        draw_bullets_scene(draw, scene, time_value)
    elif scene_type == "terminal":
        draw_terminal_scene(draw, scene, time_value, duration)
    elif scene_type == "split":
        draw_split_scene(draw, scene, time_value, duration)
    elif scene_type == "flow":
        draw_flow_scene(draw, scene, time_value, duration)
    elif scene_type == "warning":
        draw_warning_scene(draw, scene, time_value, duration)
    else:
        raise ValueError(f"unknown scene type: {scene_type}")
    if scene.get("tip") and scene_type != "title":
        draw_tip(draw, scene["tip"])

    sentences = split_sentences(scene["narration"])
    weights = [max(1, len(sentence)) for sentence in sentences]
    total_weight = sum(weights)
    target = clamp(time_value / max(0.1, audio_duration)) * total_weight
    accumulated = 0
    current = sentences[-1]
    for sentence, weight in zip(sentences, weights):
        accumulated += weight
        if target <= accumulated:
            current = sentence
            break
    draw_subtitle(draw, current)
    draw_progress(draw, time_value / duration)
    return image


def synthesize(text: str, output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    escaped = text.replace("'", "''")
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SelectVoice('Microsoft Huihui Desktop'); "
        f"$s.SetOutputToWaveFile('{output_path.as_posix()}'); "
        f"$s.Speak('{escaped}'); "
        "$s.Dispose()"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-Command", script], check=True)


def audio_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as handle:
        return handle.getnframes() / handle.getframerate()


def render_video(scene: dict, scene_index: int, wav_path: Path, output_path: Path) -> float:
    duration = max(6.0, audio_duration(wav_path) + 0.8)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    log_path = output_path.with_suffix(".ffmpeg.log")
    command = [
        imageio_ffmpeg.get_ffmpeg_exe(),
        "-y",
        "-f",
        "rawvideo",
        "-vcodec",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{WIDTH}x{HEIGHT}",
        "-r",
        str(FPS),
        "-i",
        "-",
        "-i",
        str(wav_path),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-af",
        "apad",
        "-t",
        f"{duration:.3f}",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    with log_path.open("w", encoding="utf-8") as log_handle:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log_handle)
        assert process.stdin is not None
        try:
            for frame_index in range(int(duration * FPS)):
                time_value = frame_index / FPS
                frame = render_scene(scene, scene_index, len(SCENES), time_value, duration, audio_duration(wav_path))
                process.stdin.write(frame.tobytes())
        finally:
            process.stdin.close()
        return_code = process.wait()
    if return_code != 0:
        raise RuntimeError(f"ffmpeg failed for {scene['id']}; see {log_path}")
    return duration


def write_subtitles_and_chapters(metadata: list[dict]) -> None:
    srt_blocks: list[str] = []
    chapter_lines: list[str] = []
    offset = 0.0
    for item in metadata:
        chapter_lines.append(f"{timestamp(offset)[:-4]}  {item['scene']['title']}")
        sentences = split_sentences(item["scene"]["narration"])
        weights = [max(1, len(sentence)) for sentence in sentences]
        total_weight = sum(weights)
        cursor = offset
        for sentence, weight in zip(sentences, weights):
            end = cursor + item["audio"] * weight / total_weight
            srt_blocks.append(f"{len(srt_blocks) + 1}\n{timestamp(cursor)} --> {timestamp(end)}\n{sentence}\n")
            cursor = end
        offset += item["duration"]
    OUTPUT_SRT.write_text("\n".join(srt_blocks), encoding="utf-8")
    OUTPUT_CHAPTERS.write_text("\n".join(chapter_lines) + "\n", encoding="utf-8")


def write_player(chapters: list[tuple[float, str]]) -> None:
    items = "\n".join(
        f'<li><a href="#t-{int(seconds)}">{timestamp(seconds)[:-4]} · {title}</a></li>'
        for seconds, title in chapters
    )
    html = f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Novel Engine 入门教程</title>
<style>
body{{margin:0;background:#0b1020;color:#f8fafc;font:16px/1.7 system-ui,'Microsoft YaHei',sans-serif}}
main{{max-width:980px;margin:40px auto;padding:0 20px}}
video{{width:100%;border:1px solid #2a374e;border-radius:16px;background:#000}}
h1{{margin-bottom:8px}} .muted{{color:#94a3b8}} a{{color:#6ee7b7}}
ul{{line-height:2}} code{{color:#bfdbfe}}
</style>
<main>
<h1>Novel Engine 中文入门教程</h1>
<p class="muted">约 7 分钟 · 中文旁白与字幕 · 离线假 Provider 演示</p>
<video id="player" controls preload="metadata" poster="poster.png">
  <source src="novel-engine-getting-started.mp4" type="video/mp4">
  <track kind="subtitles" src="getting-started.zh-CN.srt" srclang="zh-CN" label="中文">
</video>
<p><a href="novel-engine-getting-started.mp4" download>下载 MP4</a> · <a href="getting-started.zh-CN.srt" download>下载字幕</a> · <a href="../README.md">查看完整 README</a></p>
<h2>章节</h2><ul>{items}</ul>
<h2>开始前的命令</h2>
<p><code>python -m venv .venv</code> · <code>python -m pip install -e ".[dev]"</code></p>
<script>
document.querySelectorAll('a[href^="#t-"]').forEach((link) => {{
  link.addEventListener('click', (event) => {{
    event.preventDefault();
    const seconds = Number(link.getAttribute('href').slice(3));
    const player = document.getElementById('player');
    player.currentTime = seconds;
    player.play();
  }});
}});
</script>
</main>
</html>
"""
    (TUTORIAL_DIR / "index.html").write_text(html, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="只渲染指定场景 id，用于预览")
    args = parser.parse_args()
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR)
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)

    selected = [scene for scene in SCENES if not args.only or scene["id"] == args.only]
    if not selected:
        raise SystemExit(f"scene not found: {args.only}")
    metadata: list[dict] = []
    for index, scene in enumerate(selected):
        wav_path = AUDIO_DIR / f"{index + 1:02d}-{scene['id']}.wav"
        video_path = VIDEO_DIR / f"{index + 1:02d}-{scene['id']}.mp4"
        print(f"[{index + 1}/{len(selected)}] TTS {scene['id']}", flush=True)
        synthesize(scene["narration"], wav_path)
        voice_seconds = audio_duration(wav_path)
        print(f"[{index + 1}/{len(selected)}] Render {scene['id']} ({voice_seconds:.1f}s voice)", flush=True)
        duration = render_video(scene, index, wav_path, video_path)
        metadata.append({"scene": scene, "audio": voice_seconds, "duration": duration, "video": video_path})
        if index == 0:
            poster = render_scene(scene, 0, len(SCENES), 2.0, duration, voice_seconds)
            poster.save(OUTPUT_POSTER)
        if args.only:
            shutil.copy2(video_path, TUTORIAL_DIR / f"preview-{scene['id']}.mp4")
            print(f"preview: {TUTORIAL_DIR / f'preview-{scene['id']}.mp4'}")
            return

    concat_path = BUILD_DIR / "concat.txt"
    concat_path.write_text(
        "\n".join(f"file '{item['video'].as_posix()}'" for item in metadata) + "\n",
        encoding="utf-8",
    )
    print("Concat final video", flush=True)
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_path),
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-movflags",
            "+faststart",
            str(OUTPUT_VIDEO),
        ],
        check=True,
    )
    write_subtitles_and_chapters(metadata)
    chapters = []
    offset = 0.0
    for item in metadata:
        chapters.append((offset, item["scene"]["title"]))
        offset += item["duration"]
    write_player(chapters)
    total_seconds = sum(item["duration"] for item in metadata)
    print(f"Done: {OUTPUT_VIDEO} ({total_seconds:.1f}s)")


if __name__ == "__main__":
    main()
