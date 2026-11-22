"""把「获得宝石」视频转成页面用的 gem_earned.mp4 (H.264, 去掉音轨).

- 视频底部没有烤进按钮时 (默认), 直接原画质 remux, 不重新编码。
- 需要裁掉底部 UI 时, 用 GEM_VIDEO_CROP_BOTTOM 指定像素数, 走重编码。

用法:
    python3 scripts/import_gem_video.py
    GEM_VIDEO_CROP_BOTTOM=160 \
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
    "/mnt/f/Trae-work/学习积分兑换/获得宝石视频.mp4",
)
CROP_BOTTOM = int(os.environ.get("GEM_VIDEO_CROP_BOTTOM", "0"))


def remux_video_only() -> None:
    """只保留视频轨, 不重新编码, 避免画质损失。"""
    with av.open(SRC) as src, av.open(str(DST), mode="w") as out:
        in_stream = src.streams.video[0]
        out_stream = out.add_stream_from_template(in_stream)
        for packet in src.demux(in_stream):
            if packet.dts is None:
                continue
            packet.stream = out_stream
            out.mux(packet)


def main() -> None:
    cap = cv2.VideoCapture(SRC)
    if not cap.isOpened():
        raise SystemExit(f"打不开视频: {SRC}")
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    DST.parent.mkdir(parents=True, exist_ok=True)

    if CROP_BOTTOM <= 0:
        remux_video_only()
        print(f"wrote {DST} ({DST.stat().st_size // 1024} KB, {width}×{height}, 无裁切)")
        return

    out_h = height - CROP_BOTTOM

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
