"""telent.skill - 倒放视频 2 后与视频 1 在最佳 SSIM 帧拼接。

工作流:
  1. 把 video2 用 ffmpeg reverse + areverse 倒放(作为后半段材料)
  2. 在指定时间区间(默认 15s 附近)逐帧扫 SSIM,找 video1 与倒放 video2
     之间画面最接近的一对帧
  3. 用 ffmpeg concat filter 在该切点拼接:前半=video1(0→A帧),后半=倒放 video2(B帧→尾)
  4. 输出带原音轨的合成视频(音频也在同位置切换)

用法:
  python telent.py video1.mp4 video2.mp4
  python telent.py video1.mp4 video2.mp4 --center 15 --radius 3 --output out.mp4
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np


def reverse_video(src: str, dst: str):
    """ffmpeg reverse + areverse 倒放视频和音频,重编码 x264 CRF 18。"""
    cmd = [
        "ffmpeg", "-y", "-i", src,
        "-vf", "reverse",
        "-af", "areverse",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        dst,
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)


def ssim_fast(x: np.ndarray, y: np.ndarray) -> float:
    """简化 SSIM: 整块均值+方差+协方差,灰度 160x280 缩小版本比较。"""
    x = x.astype(np.float32); y = y.astype(np.float32)
    mx = x.mean(); my = y.mean()
    vx = x.var(); vy = y.var()
    cov = ((x - mx) * (y - my)).mean()
    c1 = (0.01 * 255) ** 2; c2 = (0.03 * 255) ** 2
    return float(((2 * mx * my + c1) * (2 * cov + c2)) /
                 ((mx * mx + my * my + c1) * (vx + vy + c2)))


def read_frames_range(video_path: str, lo: int, hi: int, thumb_wh=(160, 280)):
    """读取 video_path 从帧 lo 到 hi-1,返回 {frame_idx: 灰度缩略图}。"""
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {video_path}")
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    hi = min(hi, total)
    cap.set(cv2.CAP_PROP_POS_FRAMES, lo)
    out = {}
    try:
        for i in range(lo, hi):
            ok, f = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
            out[i] = cv2.resize(gray, thumb_wh).astype(np.float32)
    finally:
        cap.release()
    return out


def find_best_ssim(video_a: str, video_b: str, center_sec: float, radius_sec: float,
                   fps: float):
    """在两段视频 [center-radius, center+radius] 秒区间内两两比对帧 SSIM,返回最佳帧对。
    返回 (a_frame, b_frame, ssim_value)。"""
    lo = max(0, int((center_sec - radius_sec) * fps))
    hi = int((center_sec + radius_sec) * fps)
    frA = read_frames_range(video_a, lo, hi)
    frB = read_frames_range(video_b, lo, hi)
    if not frA or not frB:
        raise RuntimeError("在指定区间内读不到帧")
    best = (-1, -1, -1.0)
    for ia, fa in frA.items():
        for ib, fb in frB.items():
            s = ssim_fast(fa, fb)
            if s > best[2]:
                best = (ia, ib, s)
    return best


def concat_at_split(video_a: str, video_b: str, a_end_frame: int, b_start_frame: int,
                    fps: float, audio_rate: int, output: str):
    """用 ffmpeg concat filter 按切点拼接: A 第 0 到 a_end_frame 帧(含) + B 从 b_start_frame 帧开始。"""
    a_end_sample = int(round((a_end_frame + 1) / fps * audio_rate))
    b_start_sample = int(round(b_start_frame / fps * audio_rate))
    filt = (
        f"[0:v]trim=end_frame={a_end_frame + 1},setpts=PTS-STARTPTS[v0];"
        f"[0:a]atrim=end_sample={a_end_sample},asetpts=PTS-STARTPTS[a0];"
        f"[1:v]trim=start_frame={b_start_frame},setpts=PTS-STARTPTS[v1];"
        f"[1:a]atrim=start_sample={b_start_sample},asetpts=PTS-STARTPTS[a1];"
        f"[v0][a0][v1][a1]concat=n=2:v=1:a=1[outv][outa]"
    )
    cmd = [
        "ffmpeg", "-y", "-i", video_a, "-i", video_b,
        "-filter_complex", filt,
        "-map", "[outv]", "-map", "[outa]",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        output,
    ]
    subprocess.run(cmd, check=True)


def probe_video(path: str):
    """返回 (fps, audio_sample_rate)。音频采样率取 0:a:0,取不到默认 44100。"""
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.release()
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "quiet", "-select_streams", "a:0",
            "-show_entries", "stream=sample_rate",
            "-of", "default=nw=1:nk=1", path,
        ], stderr=subprocess.DEVNULL).decode("utf-8", errors="replace").strip()
        audio_rate = int(out) if out else 44100
    except Exception:
        audio_rate = 44100
    return fps, audio_rate


def telent(video1: str, video2: str, output: str, center_sec: float, radius_sec: float):
    """主流程:倒放 video2 → 在 [center±radius] 找 SSIM 最佳 → 拼接。"""
    # Windows 中文路径: 全流程在 ASCII 临时目录里处理,最后搬回
    v1_non_ascii = any(ord(c) > 127 for c in video1)
    v2_non_ascii = any(ord(c) > 127 for c in video2)
    out_non_ascii = any(ord(c) > 127 for c in output)

    tmp_dir = tempfile.mkdtemp(prefix="telent_")
    try:
        work_v1 = video1
        work_v2 = video2
        work_out = output
        if v1_non_ascii:
            work_v1 = os.path.join(tmp_dir, "in1.mp4")
            shutil.copy2(video1, work_v1)
        if v2_non_ascii:
            work_v2 = os.path.join(tmp_dir, "in2.mp4")
            shutil.copy2(video2, work_v2)
        if out_non_ascii:
            work_out = os.path.join(tmp_dir, "out.mp4")

        # 1. 倒放 video2
        reversed_path = os.path.join(tmp_dir, "in2_reversed.mp4")
        print(f"[1/3] 倒放 {os.path.basename(video2)}...")
        reverse_video(work_v2, reversed_path)

        # 2. 扫 SSIM
        fps, audio_rate = probe_video(work_v1)
        print(f"[2/3] 在 {center_sec - radius_sec:.1f}~{center_sec + radius_sec:.1f}s 区间找 SSIM 最高帧对 (fps={fps})...")
        a_frame, b_frame, s = find_best_ssim(work_v1, reversed_path, center_sec, radius_sec, fps)
        print(f"       最佳匹配: video1 帧 {a_frame} (t={a_frame/fps:.3f}s)  <->  reversed 帧 {b_frame} (t={b_frame/fps:.3f}s)  SSIM={s:.4f}")

        # 3. 拼接: 前半 video1 含 a_frame,后半 reversed 从 b_frame+1 开始
        # (避免在 a_frame 和 b_frame 是同一帧的原始画面时重复显示)
        b_start = b_frame + 1
        print(f"[3/3] 拼接 video1 [0..{a_frame}] + reversed [{b_start}..末尾]...")
        concat_at_split(work_v1, reversed_path, a_frame, b_start, fps, audio_rate, work_out)

        if work_out != output:
            shutil.move(work_out, output)
        print(f"\n完成! {output}")
        print(f"切点: video1 {a_frame/fps:.3f}s -> reversed_video2 {b_start/fps:.3f}s, SSIM={s:.4f}")
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    interactive = len(sys.argv) <= 1
    if len(sys.argv) > 1:
        parser = argparse.ArgumentParser(description="telent: 前半 video1 + 倒放 video2 后半,按 SSIM 最高切点拼接")
        parser.add_argument("video1", help="前半段视频(保留正常方向)")
        parser.add_argument("video2", help="后半段视频(将被倒放)")
        parser.add_argument("--output", default=None, help="输出路径(默认 <video1_stem>_telent.mp4)")
        parser.add_argument("--center", type=float, default=15.0, help="搜索中心秒数 (默认 15.0)")
        parser.add_argument("--radius", type=float, default=3.0, help="搜索半径秒数 (默认 3.0,即 12~18s 区间)")
        args = parser.parse_args()
        video1 = args.video1
        video2 = args.video2
        output = args.output
        center = args.center
        radius = args.radius
    else:
        print("=== telent: 视频正倒拼接 ===\n")
        video1 = input("视频 1 (前半段,正放): ").strip().strip('"')
        video2 = input("视频 2 (后半段,将倒放): ").strip().strip('"')
        output = None
        center = 15.0
        radius = 3.0

    def pause():
        if interactive:
            try:
                input("\n按回车退出...")
            except EOFError:
                pass

    for p, label in [(video1, "video1"), (video2, "video2")]:
        if not os.path.isfile(p):
            print(f"{label} 文件不存在: {p}")
            pause()
            sys.exit(1)

    if output is None:
        src = Path(video1)
        output = str(src.parent / f"{src.stem}_telent.mp4")

    telent(video1, video2, output, center, radius)
    pause()


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"\n出错: {e}")
        import traceback
        traceback.print_exc()
        if len(sys.argv) <= 1:
            try:
                input("\n按回车退出...")
            except EOFError:
                pass
