---
name: telent.skill
description: "telent: 视频'正倒拼接'工具。输入两段视频,自动倒放 video2,在指定时间窗口(默认 15s 附近 ±3s)逐帧扫 SSIM,找到两段画面最接近的帧对,在切点无缝拼接成一个新视频——前半用 video1 正放,后半用 video2 倒放。典型场景:video1 前半质量好、video2 后半质量好,想拼出一个完整优质版本;或制作'先播再倒'循环效果。触发关键词:\"拼接视频\",\"正倒拼接\",\"倒放拼接\",\"SSIM 最佳切点\",\"telent\",\"两段视频合成一段\"。"
---

# telent.skill

> video1(正放)+ reverse(video2)→ 在 SSIM 最高处拼接,输出一段完整视频,带音轨同步切换。

## 能解决什么问题

- 两段同源视频,前段在 video1 里质量好、后段在 video2 里质量好
- 想把 video1 的前半 + video2 倒放的后半缝成一个连贯视频
- 自动找"最平滑的切换点"避免突兀画面切换

## 核心命令

```bash
python scripts/telent.py video1.mp4 video2.mp4
```

默认在 12~18 秒区间扫描 SSIM 最高帧对并拼接,输出 `<video1_stem>_telent.mp4`(带原音轨,音频随画面在切点切换)。

## 参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `video1` | 必填 | 前半段视频,正放使用 |
| `video2` | 必填 | 后半段视频,脚本会自动倒放 |
| `--output PATH` | `<video1_stem>_telent.mp4` | 输出路径 |
| `--center SEC` | `15.0` | 搜索区间中心秒数 |
| `--radius SEC` | `3.0` | 搜索半径秒数(默认 12-18s 共 6 秒) |

## 工作流

1. **倒放 video2**:ffmpeg `reverse` + `areverse` 滤镜同时倒放视频和音频,重编码 x264 CRF 18
2. **扫 SSIM**:在 `[center-radius, center+radius]` 秒区间内,对 video1 和倒放后的 video2 逐帧两两计算简化 SSIM(灰度 160×280 缩略图,块均值+方差+协方差),取最高分的帧对
3. **精确切分拼接**:ffmpeg `concat` filter 按帧号切分:video1 从 0 到匹配帧(含) + 倒放 video2 从匹配帧+1 到结尾,视频+音频同步切换
4. **输出**:带原音轨、切点平滑、重编码 x264 CRF 18 的完整视频

## 跨帧号匹配 vs 同号帧匹配

本 skill 采用**跨帧号**匹配(video1 帧 a ↔ reversed 帧 b,a 可以 ≠ b)。
虽然切点两侧时间戳有几帧差(通常 0.1~0.2s),但画面连续性(SSIM)最优。
当两段视频同源时,肉眼对这个小时间偏移不敏感,视觉"连接"感更强。

如果需要严格时间线对齐可以改代码只扫 a==b,代价是 SSIM 略降(实测 0.93 → 0.91)。

## 使用场景

**适合:**
- 同一场景两个拍摄版本(手抖版 + 稳定版)各有一半能用
- AI 生成视频前段/后段质量参差,需要组合
- 制作先正放再倒放的循环效果

**不适合:**
- 两段完全不同内容的视频(SSIM 会很低,切换必然不连贯)
- 时长差异极大无法覆盖 `--center` 区间的素材

## 效果示例

实测 ACT ANIMATE 正片 + ACT ANIMATE 正片倒放:
- 切点:video1 帧 492 (16.400s) ↔ reversed 帧 489 (16.300s)
- SSIM = 0.9325(12~18s 区间最优)
- 帧号差 3 帧(0.1s),视觉切换无明显割裂感

## 环境依赖

```bash
pip install opencv-python numpy
```

FFmpeg 需在系统 PATH 可用(倒放 + 拼接重编码都依赖它)。

## Windows 中文路径

已内置 ASCII 临时目录兜底,支持输入/输出路径含中文。

## GitHub

https://github.com/gavinguang-ctrl/telent.skill
