# telent.skill

> **video1(正放) + reverse(video2) → 在 SSIM 最高处拼接**
>
> 把两段同源视频的前半和后半缝成一段优质的完整视频,自动找最平滑切换点。

## 快速上手

```bash
pip install opencv-python numpy
python scripts/telent.py video1.mp4 video2.mp4
```

默认在 12~18 秒区间找 SSIM 最高的帧对,从那里拼接。video2 会被自动倒放。

## 典型用途

- 同一场景的两个版本,video1 前段质量好 + video2 后段质量好 → 拼成完整优质版本
- AI 生成视频前后质量参差,组合取优
- 制作"先正放再倒放"的循环效果

## 参数

```bash
python scripts/telent.py video1.mp4 video2.mp4 \
  --center 15 \
  --radius 3 \
  --output out.mp4
```

- `--center 15`:搜索中心(秒),默认 15
- `--radius 3`:搜索半径(秒),默认 3 → 扫 12~18s 区间
- `--output`:输出路径,默认 `<video1_stem>_telent.mp4`

## 原理

1. ffmpeg `reverse` + `areverse` 倒放 video2 的画面和音频
2. 在指定时间窗口逐帧扫 SSIM(灰度缩略图 160×280 的块均值/方差/协方差),找两段画面最接近的帧对
3. ffmpeg concat filter 按帧精确切分:video1 前半 + reversed 后半,音视频同步切换
4. x264 CRF 18 重编码输出,带原音轨(video1 的音频切到 reversed video2 的音频)

## 跨帧号匹配

Skill 允许 video1 的帧 A 配 reversed 的帧 B(A ≠ B),通常切点两侧时间戳差 0.1-0.2 秒。
这换来画面最匹配,视觉切换更平滑。实测 SSIM 0.93(严格同号帧只能拿到 0.91)。

## License

MIT
