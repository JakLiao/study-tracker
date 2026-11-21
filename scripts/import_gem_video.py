"""把 视频.mp4 裁成 720×800、去掉底部「确定」按钮, 转成 H.264.

用法:
    GEM_VIDEO_SRC='/mnt/f/Trae-work/学习积分兑换/视频.mp4' \
      python3 scripts/import_gem_video.py
"""
from __future__ import annotations

import os
from fractions import Fraction
from pathlib import Path

import av
import cv2

ROOT = Path(__file__).resolve().parent.parent
DST = ROOT / "app" / "static" / "assets" / "gems" / "gem_earned.mp4"
SRC = os.environ.get(
    "GEM_VIDEO_SRC",
    "/mnt/f/Trae-work/学习积分兑换/视频.mp4",
)


def main() -> None:
    cap = cv2.VideoCapture(SRC)
    if not cap.isOpened():
        raise SystemExit(f"打不开视频: {SRC}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    # 原片 720×960, 底部约 160px 是烤进画面的「确定」按钮/水印。
    out_h = min(800, height)
    DST.parent.mkdir(parents=True, exist_ok=True)

    out = av.open(str(DST), mode="w")
    stream = out.add_stream("libx264", rate=round(fps))
    stream.width = width
    stream.height = out_h
    stream.pix_fmt = "yuv420p"
    stream.options = {"crf": "26", "preset": "medium"}

    frames = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        frame = frame[:out_h, :width]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        vf = av.VideoFrame.from_ndarray(rgb, format="rgb24")
        vf.pts = frames
        vf.time_base = Fraction(1, round(fps))
        for packet in stream.encode(vf):
            out.mux(packet)
        frames += 1
    for packet in stream.encode():
        out.mux(packet)
    out.close()
    cap.release()
    print(f"wrote {DST} ({frames} frames, {DST.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
