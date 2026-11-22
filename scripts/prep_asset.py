"""把带底色的原始美术图处理成透明底、正方形、指定尺寸的 webp 图标。

用法:
    python scripts/prep_asset.py app/static/assets/gems/宝石.png --force
    python scripts/prep_asset.py app/static/assets/items/创世雷.png --method mirror --force
    python scripts/prep_asset.py a.png b.png --size 256 --quality 88

处理流程:
1. 取四边像素中位数作为背景色, 计算每个像素到背景色的距离
2. 用 GrabCut 分离主体, 只保留最大连通域并填洞
3. 按 --method 修正轮廓:
   - auto : 左右近似对称用 mirror, 否则用 hull, 都不合适就保留 GrabCut 结果
   - mirror: 以顶部窄带的中线为轴, 用左边界镜像出右边界 (适合正面对称的图标, 能去掉单侧阴影)
   - hull : 凸包 (适合宝石、晶体这类凸形物体)
   - none : 直接使用 GrabCut 结果
4. 羽化边缘、按主体裁切、补成正方形、预乘 alpha 缩放
5. 导出 webp (默认 256x256, quality 88)

依赖: pillow numpy opencv-python scipy

浅色对称物体(如神秘蛋)用 --smooth-boundary; 需要保留柔和光晕时加 --glow,
并用 --mask-from 复用同构图另一张图的遮罩。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter
from scipy.ndimage import gaussian_filter1d, median_filter


def _bg_color(rgb: np.ndarray) -> np.ndarray:
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    return np.median(border, axis=0)


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """填掉主体内部的透明洞 (例如玻璃罐里的高光)."""
    h, w = mask.shape
    inv = ((1 - mask) * 255).astype(np.uint8)
    flood = inv.copy()
    cv2.floodFill(flood, np.zeros((h + 2, w + 2), np.uint8), (0, 0), 0)
    return np.clip(mask + (flood > 0), 0, 1).astype(np.uint8)


def _grabcut_mask(rgb: np.ndarray, dist: np.ndarray, strong_threshold: float) -> np.ndarray:
    h, w = rgb.shape[:2]
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    strong = (dist > strong_threshold).astype(np.uint8)
    strong = cv2.morphologyEx(strong, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    sure_fg = cv2.erode(strong, np.ones((15, 15), np.uint8))

    seeds = np.full((h, w), cv2.GC_PR_BGD, np.uint8)
    seeds[sure_fg > 0] = cv2.GC_FGD
    band = max(8, min(h, w) // 25)
    seeds[:band, :] = cv2.GC_BGD
    seeds[-band:, :] = cv2.GC_BGD
    seeds[:, :band] = cv2.GC_BGD
    seeds[:, -band:] = cv2.GC_BGD

    bg_model = np.zeros((1, 65), np.float64)
    fg_model = np.zeros((1, 65), np.float64)
    cv2.grabCut(bgr, seeds, None, bg_model, fg_model, 6, cv2.GC_INIT_WITH_MASK)
    mask = np.where((seeds == cv2.GC_FGD) | (seeds == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)

    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count > 1:
        largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        mask = np.where(labels == largest, 1, 0).astype(np.uint8)
    return _fill_holes(mask)


def _symmetry_center(mask: np.ndarray) -> float:
    """用主体顶部 5% 行的水平中线作为镜像轴, 避开底部阴影干扰."""
    ys, xs = np.where(mask > 0)
    top = int(ys.min())
    band = ys <= top + max(1, int((ys.max() - top) * 0.05))
    rows: dict[int, list[int]] = {}
    for y, x in zip(ys[band], xs[band]):
        rows.setdefault(int(y), []).append(int(x))
    centers = [(min(v) + max(v)) / 2 for v in rows.values()]
    return float(np.median(centers))


def _mirror_mask(mask: np.ndarray, center: float | None = None) -> np.ndarray:
    cx = center if center is not None else _symmetry_center(mask)
    out = np.zeros_like(mask)
    for y in range(mask.shape[0]):
        xs = np.where(mask[y] > 0)[0]
        if not len(xs):
            continue
        left = int(xs.min())
        right = int(round(2 * cx - left))
        if right > left:
            out[y, left:min(right + 1, mask.shape[1])] = 1
    return out


def _hull_mask(mask: np.ndarray) -> np.ndarray:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return mask
    contour = max(contours, key=cv2.contourArea)
    hull = cv2.convexHull(contour)
    out = np.zeros_like(mask)
    cv2.drawContours(out, [hull], -1, 1, -1)
    return out


def _symmetry_error(mask: np.ndarray) -> float:
    """左右轮廓偏差 / 主体宽度, 用来判断能不能用 mirror."""
    ys, xs = np.where(mask > 0)
    width = float(xs.max() - xs.min())
    if width <= 0:
        return 1.0
    cx = _symmetry_center(mask)
    errors = []
    for y in range(int(ys.min()), int(ys.max()) + 1):
        row = np.where(mask[y] > 0)[0]
        if not len(row):
            continue
        mirrored = 2 * cx - row.min()
        errors.append(abs(mirrored - row.max()))
    return float(np.median(errors)) / width if errors else 1.0


def _refine(mask: np.ndarray, method: str, center: float | None = None) -> tuple[np.ndarray, str]:
    if method == "mirror":
        return _mirror_mask(mask, center), "mirror"
    if method == "hull":
        return _hull_mask(mask), "hull"
    if method == "none":
        return mask, "none"
    # auto: 对称优先 (能顺便去掉单侧投影), 否则凸包, 再不行原样保留
    if _symmetry_error(mask) < 0.02:
        return _mirror_mask(mask), "mirror"
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if contours:
        contour = max(contours, key=cv2.contourArea)
        hull_area = cv2.contourArea(cv2.convexHull(contour))
        obj_area = cv2.contourArea(contour)
        if hull_area > 0 and obj_area / hull_area > 0.93:
            return _hull_mask(mask), "hull"
    return mask, "none"


def _smooth_egg_mask(rgb: np.ndarray, sat_threshold: float, center: float | None,
                     bottom: int | None) -> np.ndarray:
    """浅色对称物体(如神秘蛋): 用饱和度取主体, 平滑左边界后镜像, 避免底色相近导致 GrabCut 漏边."""
    h, w = rgb.shape[:2]
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = (hsv[..., 1] > sat_threshold).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    mask = _fill_holes(_largest_component(mask))

    ys, xs = np.where(mask > 0)
    top = int(ys.min())
    end = bottom if bottom is not None else int(ys.max())
    cx = center if center is not None else (xs.min() + xs.max()) / 2

    rows = np.arange(top, end + 1)
    left = np.full(rows.shape, np.nan)
    for idx, y in enumerate(rows):
        row = np.where(mask[y] > 0)[0]
        if len(row):
            left[idx] = row.min()
    valid = ~np.isnan(left)
    if valid.sum() < 10:
        raise SystemExit("平滑边界失败: 有效轮廓行太少")
    left = np.interp(rows, rows[valid], left[valid])
    left = gaussian_filter1d(median_filter(left, size=31), sigma=8)

    out = np.zeros((h, w), np.uint8)
    for y, xl in zip(rows, left):
        l, r = int(round(xl)), int(round(2 * cx - xl))
        if r > l:
            out[y, max(0, l):min(r + 1, w)] = 1
    return _fill_holes(out)


def _largest_component(mask: np.ndarray) -> np.ndarray:
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if count <= 1:
        return mask
    largest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    return np.where(labels == largest, 1, 0).astype(np.uint8)


def _trim_shadow(mask: np.ndarray, dist: np.ndarray, core_threshold: float, pad: int = 4) -> np.ndarray:
    """逐列找到主体核心的最低点, 把再往下的半透明投影裁掉."""
    core = dist > core_threshold
    out = mask.copy()
    for x in range(mask.shape[1]):
        ys = np.where(core[:, x])[0]
        if len(ys):
            out[int(ys.max()) + pad:, x] = 0
    return out


def _square_rgba(rgb: np.ndarray, mask: np.ndarray, margin: int,
                 bbox_mask: np.ndarray | None = None) -> np.ndarray:
    ys, xs = np.where((bbox_mask if bbox_mask is not None else mask) > 0)
    if not len(xs):
        raise SystemExit("没有检测到主体, 请用 --strong-threshold 调整阈值")
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    side = max(x1 - x0, y1 - y0) + margin * 2
    left, top = int(round(cx - side / 2)), int(round(cy - side / 2))
    rgba = np.dstack([rgb, mask])
    canvas = np.zeros((side, side, 4), np.uint8)
    sx0, sy0 = max(0, left), max(0, top)
    sx1, sy1 = min(rgb.shape[1], left + side), min(rgb.shape[0], top + side)
    canvas[sy0 - top:sy1 - top, sx0 - left:sx1 - left] = rgba[sy0:sy1, sx0:sx1]
    return canvas


def _resize_premultiplied(canvas: np.ndarray, size: int) -> np.ndarray:
    alpha = canvas[..., 3:4].astype(np.float32) / 255.0
    premul = np.concatenate(
        [canvas[..., :3].astype(np.float32) * alpha, canvas[..., 3:4].astype(np.float32)],
        axis=2,
    )
    small = cv2.resize(premul, (size, size), interpolation=cv2.INTER_AREA)
    a = np.clip(small[..., 3:4], 0, 255)
    rgb = np.where(a > 0, small[..., :3] / np.maximum(a / 255.0, 1e-6), 0)
    return np.dstack([np.clip(rgb, 0, 255), a]).astype(np.uint8)


def process(src: Path, dst: Path, args: argparse.Namespace) -> None:
    rgb = np.asarray(Image.open(src).convert("RGB"))
    mask_rgb = rgb
    if args.smooth_boundary and args.mask_from:
        mask_rgb = np.asarray(Image.open(args.mask_from).convert("RGB"))
    # 有 mask-from 时用它估计底色: 发光版本四边被光晕覆盖, 直接取边会偏色
    bg = _bg_color(mask_rgb)
    dist = np.linalg.norm(rgb.astype(np.float32) - bg, axis=2)

    if args.smooth_boundary:
        mask = _smooth_egg_mask(mask_rgb, args.sat_threshold, args.center, args.bottom)
        if mask.shape != rgb.shape[:2]:
            mask = cv2.resize(mask, (rgb.shape[1], rgb.shape[0]), interpolation=cv2.INTER_NEAREST)
        used = "smooth"
    else:
        mask = _grabcut_mask(rgb, dist, args.strong_threshold)
        mask, used = _refine(mask, args.method, args.center)
        if args.trim_shadow:
            mask = _trim_shadow(mask, dist, args.core_threshold)
            mask = _largest_component(mask)
        mask = cv2.erode(mask, np.ones((3, 3), np.uint8), iterations=args.erode)

    alpha = mask.astype(np.float32)
    if args.glow:
        # 用局部对比度识别光束/火花, 忽略整幅画面的暖色底色; 再按离主体的距离衰减,
        # 这样既能保留一点光晕, 又不会把角落的水印带进来。
        low_freq = cv2.GaussianBlur(rgb.astype(np.float32), (0, 0), 45)
        local = np.linalg.norm(rgb.astype(np.float32) - low_freq, axis=2)
        soft = np.clip((local - args.glow_low) / max(args.glow_high - args.glow_low, 1), 0, 1)
        outside = cv2.distanceTransform((1 - mask).astype(np.uint8), cv2.DIST_L2, 5)
        soft = soft * np.clip(1 - outside / max(args.glow_radius, 1), 0, 1)
        alpha = np.maximum(alpha * 255.0, soft * 255.0 * (1 - mask))
    else:
        alpha = alpha * 255.0
    alpha = np.asarray(Image.fromarray(alpha.astype(np.uint8)).filter(
        ImageFilter.GaussianBlur(args.feather)))

    canvas = _square_rgba(rgb, alpha, args.margin, bbox_mask=mask)
    out = _resize_premultiplied(canvas, args.size)

    dst.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGBA").save(dst, "WEBP", quality=args.quality, method=6)
    ys, xs = np.where(alpha > 8)
    print(
        f"{src.name} -> {dst} | bg={tuple(int(v) for v in bg)} method={used} "
        f"bbox={xs.min()},{ys.min()},{xs.max()},{ys.max()} "
        f"size={args.size} bytes={dst.stat().st_size}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="原始素材 -> 透明底方形 webp 图标")
    parser.add_argument("src", nargs="+", type=Path, help="原始 png/jpg 路径")
    parser.add_argument("-o", "--output", type=Path, help="输出路径 (仅单个输入时可用)")
    parser.add_argument("--size", type=int, default=256, help="输出边长, 默认 256")
    parser.add_argument("--quality", type=int, default=88, help="webp 质量, 默认 88")
    parser.add_argument("--method", choices=["auto", "mirror", "hull", "none"], default="auto")
    parser.add_argument("--center", type=float, help="mirror 镜像轴 x 坐标, 默认自动取顶部窄带中线")
    parser.add_argument("--smooth-boundary", action="store_true",
                        help="用饱和度取主体并平滑镜像边界, 适合浅色对称物体(如神秘蛋)")
    parser.add_argument("--sat-threshold", type=float, default=40.0,
                        help="smooth-boundary 的饱和度阈值 0-255, 默认 40")
    parser.add_argument("--bottom", type=int, help="smooth-boundary 的主体底部行, 默认自动")
    parser.add_argument("--mask-from", type=Path, help="从另一张同构图图片提取遮罩")
    parser.add_argument("--glow", action="store_true", help="主体外保留柔光和地面光晕")
    parser.add_argument("--glow-low", type=float, default=8.0, help="柔光起始局部对比度, 默认 8")
    parser.add_argument("--glow-high", type=float, default=70.0, help="柔光完全 opaque 的局部对比度, 默认 70")
    parser.add_argument("--glow-radius", type=float, default=30.0,
                        help="柔光离主体的衰减距离(源图像素), 默认 30")
    parser.add_argument("--margin", type=int, default=10, help="主体四周留白像素, 默认 10")
    parser.add_argument("--erode", type=int, default=1, help="收缩轮廓像素, 默认 1, 去掉底色白边")
    parser.add_argument("--feather", type=float, default=1.0, help="边缘羽化半径, 默认 1.0")
    parser.add_argument("--strong-threshold", type=float, default=110.0,
                        help="判定主体的颜色距离阈值, 默认 110")
    parser.add_argument("--trim-shadow", action="store_true",
                        help="逐列裁掉主体下方的半透明投影")
    parser.add_argument("--core-threshold", type=float, default=240.0,
                        help="阴影裁剪时认定主体核心的颜色距离, 默认 240")
    parser.add_argument("--force", action="store_true", help="覆盖已存在的输出文件")
    args = parser.parse_args()

    if args.output and len(args.src) > 1:
        raise SystemExit("多个输入时不能指定 -o, 输出会与输入同目录同名")

    for src in args.src:
        if not src.exists():
            raise SystemExit(f"找不到文件: {src}")
        dst = args.output or src.with_suffix(".webp")
        if dst.exists() and not args.force:
            raise SystemExit(f"{dst} 已存在, 确认覆盖请加 --force")
        process(src, dst, args)


if __name__ == "__main__":
    sys.exit(main())
