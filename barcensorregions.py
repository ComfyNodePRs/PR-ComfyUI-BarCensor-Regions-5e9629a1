
"""
BarCensorRegions - ComfyUI custom node
===============================

Censor regions with solid COLOR BARS instead of mosaic.

Supports:
    whole_mask       : Process the entire mask as one region.
    separate_regions : Detect disconnected regions and process each
                       independently, combining all bars into one image.

Geometry contract:
    Every bar group is generated independently from its own region.
    Bars within each group remain parallel by construction.

Angle sources:
    auto_rect      : Minimum area rectangle long-axis angle.
    auto_pca       : Principal axis of the mask.
    manual         : User supplied degrees.
    horizontal     : Horizontal bars.
    vertical       : Vertical bars.
    diagonal_down  : 45 degrees.
    diagonal_up    : -45 degrees.

Bar orientation:
    along_axis       : Bars run along the main axis.
    across_axis      : Bars run across the main axis.
    axis_plus_offset : Main axis plus axis_offset degrees.

Thickness:
    auto   : Thickness = period * thickness_ratio.
    manual : Fixed thickness, clamped by period * thickness_ratio.

Default shape:
    rectangle : Straight edges, sharp corners.
    conform_mask : Bars follow the mask silhouette.
"""

import math

import numpy as np
import torch

try:
    import cv2

    _HAS_CV2 = True
except Exception:
    cv2 = None
    _HAS_CV2 = False


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def _parse_color(preset: str, hex_str: str):
    """Return an (r, g, b) tuple in 0..1."""
    if preset == "black":
        return (0.0, 0.0, 0.0)
    if preset == "white":
        return (1.0, 1.0, 1.0)
    if preset == "gray":
        return (0.5, 0.5, 0.5)

    s = (hex_str or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)

    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (r, g, b)
    except Exception:
        return (0.0, 0.0, 0.0)


def _region_from_mask(mask, h, w, invert=False):
    """mask (torch [H,W] or None) -> float32 region array [H,W] in 0..1."""
    if mask is None:
        return np.ones((h, w), dtype=np.float32)

    m = mask.detach().cpu().numpy()

    while m.ndim > 2:
        m = m[0]

    m = m.astype(np.float32)

    if m.shape != (h, w):
        if _HAS_CV2:
            m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
        else:
            m = np.ones((h, w), dtype=np.float32)

    region = np.clip(m, 0.0, 1.0)

    if invert:
        region = 1.0 - region

    return region


def _split_regions(region, min_area=20, max_regions=8):
    """
    Split a region mask into separate connected components.

    Returns a list of float32 [H,W] masks, largest first.
    Uses 8-way connectivity.
    """
    if not _HAS_CV2:
        return [region]

    binary = (region > 0.5).astype(np.uint8)

    num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(
        binary,
        connectivity=8
    )

    components = []

    for label_index in range(1, num_labels):
        area = stats[label_index, cv2.CC_STAT_AREA]

        if area >= min_area:
            components.append((label_index, area))

    components.sort(key=lambda item: item[1], reverse=True)
    components = components[:max_regions]

    regions = []

    for label_index, _ in components:
        component = (labels == label_index).astype(np.float32)
        regions.append(component)

    return regions


def _pca_angle(region):
    """Principal axis of the mask, in degrees."""
    ys, xs = np.nonzero(region > 0.5)

    if xs.size < 2:
        return 0.0

    pts = np.stack(
        [xs.astype(np.float64), ys.astype(np.float64)],
        axis=1
    )

    pts = pts - pts.mean(axis=0)
    cov = (pts.T @ pts) / max(1, pts.shape[0] - 1)

    vals, vecs = np.linalg.eigh(cov)
    vec = vecs[:, int(np.argmax(vals))]

    return math.degrees(math.atan2(vec[1], vec[0]))


def _min_area_rect_angle(region):
    """
    Fit a minimum area rectangle to the mask and return the rotation
    of its LONG side relative to 0 degrees.
    """
    if not _HAS_CV2:
        return _pca_angle(region)

    binary = (region > 0.5).astype(np.uint8)

    contours, _ = cv2.findContours(
        binary,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    if not contours:
        return 0.0

    cnt = max(contours, key=cv2.contourArea)

    if cv2.contourArea(cnt) <= 0 or len(cnt) < 3:
        return _pca_angle(region)

    box = cv2.boxPoints(cv2.minAreaRect(cnt)).astype(np.float64)

    best_vec, best_len = None, -1.0

    for i in range(4):
        d = box[(i + 1) % 4] - box[i]
        length = float(d[0] * d[0] + d[1] * d[1])

        if length > best_len:
            best_len, best_vec = length, d

    if best_vec is None or best_len <= 0.0:
        return _pca_angle(region)

    ang = math.degrees(math.atan2(best_vec[1], best_vec[0]))

    return ((ang + 90.0) % 180.0) - 90.0


def _resolve_angle(region, mode: str, manual_deg: float):
    """Angle of bar #1 in degrees. 0 = horizontal, 90 = vertical."""
    if mode == "horizontal":
        return 0.0, "horizontal"

    if mode == "vertical":
        return 90.0, "vertical"

    if mode == "diagonal_down":
        return 45.0, "diagonal_down"

    if mode == "diagonal_up":
        return -45.0, "diagonal_up"

    if mode == "manual":
        return float(manual_deg), "manual"

    if mode == "auto_pca":
        return _pca_angle(region), "auto_pca"

    return _min_area_rect_angle(region), "auto_rect"


def _normalize_angle(deg):
    """Fold an angle into [-90, 90)."""
    return ((float(deg) + 90.0) % 180.0) - 90.0


def _apply_orientation(base_deg, orientation, offset_deg):
    """Turn the region's main axis into the actual bar direction."""
    if orientation == "across_axis":
        return _normalize_angle(base_deg + 90.0)

    if orientation == "axis_plus_offset":
        return _normalize_angle(base_deg + float(offset_deg))

    return _normalize_angle(base_deg)


def _rotated_frame(h, w, cx, cy, angle_deg):
    """Return per-pixel U and V grids."""
    a = math.radians(float(angle_deg))
    ca, sa = math.cos(a), math.sin(a)

    X = np.arange(w, dtype=np.float32)[None, :]
    Y = np.arange(h, dtype=np.float32)[:, None]

    U = (X - cx) * ca + (Y - cy) * sa
    V = -(X - cx) * sa + (Y - cy) * ca

    return U, V


def build_bar_mask(region, angle_deg, bar_count, thickness_px,
                   shape="rectangle", length_mode="fit_region",
                   length_overflow=0, region_pad=0,
                   thickness_mode="auto", thickness_ratio=0.8):
    """
    Build the censor bar mask.

    region: [H,W] float32, >0.5 marks the area to censor.
    Returns: ([H,W] float32 bar mask, info dict).
    """
    h, w = region.shape

    info = {
        "thickness": 0.0,
        "period": 0.0,
        "block_w": 0.0,
        "block_h": 0.0
    }

    ys, xs = np.nonzero(region > 0.5)

    if xs.size == 0:
        return np.zeros((h, w), dtype=np.float32), info

    cx = float(xs.mean())
    cy = float(ys.mean())

    U, V = _rotated_frame(h, w, cx, cy, angle_deg)

    ru = U[ys, xs]
    rv = V[ys, xs]

    u0, u1 = float(ru.min()), float(ru.max())
    v0, v1 = float(rv.min()), float(rv.max())

    count = max(1, int(bar_count))
    ov = float(length_overflow)
    pad = float(region_pad)
    ratio = float(thickness_ratio)

    full = math.hypot(w, h)
    bars = np.zeros((h, w), dtype=np.float32)

    if shape == "conform_mask":

        if pad > 0 and _HAS_CV2:
            k = int(pad) * 2 + 1

            region = cv2.dilate(
                region,
                np.ones((k, k), dtype=np.uint8),
                iterations=1
            )

            ys, xs = np.nonzero(region > 0.5)

            if xs.size == 0:
                return bars, info

            ru = U[ys, xs]
            rv = V[ys, xs]

            u0, u1 = float(ru.min()), float(ru.max())
            v0, v1 = float(rv.min()), float(rv.max())

        extent = max(v1 - v0, 1.0)
        v_mid = 0.5 * (v0 + v1)

        u0 -= ov
        u1 += ov

        if count == 1:
            period, thick = extent, extent
        else:
            period = extent / count

            if thickness_mode == "auto":
                thick = max(period * ratio, 1.0)
            else:
                thick = max(
                    min(float(thickness_px), period * ratio),
                    1.0
                )

        info.update({
            "thickness": thick,
            "period": period,
            "block_w": u1 - u0,
            "block_h": extent
        })

        for k in range(count):
            vc = v_mid + (k - (count - 1) / 2.0) * period

            band = (
                (V >= vc - thick / 2.0) &
                (V <= vc + thick / 2.0) &
                (region > 0.5)
            )

            if not band.any():
                continue

            if length_mode == "full_image":
                bu0, bu1 = -full, full
            else:
                ub = U[band]
                bu0 = float(ub.min()) - ov
                bu1 = float(ub.max()) + ov

            bars[band & (U >= bu0) & (U <= bu1)] = 1.0

        return bars, info

    # Rectangle: straight edges, sharp corners.
    u0 -= (ov + pad)
    u1 += (ov + pad)

    v0 -= pad
    v1 += pad

    extent = max(v1 - v0, 1.0)
    v_mid = 0.5 * (v0 + v1)

    if count == 1:
        period, thick = extent, extent
    else:
        period = extent / count

        if thickness_mode == "auto":
            thick = max(period * ratio, 1.0)
        else:
            thick = max(
                min(float(thickness_px), period * ratio),
                1.0
            )

    if length_mode == "full_image":
        u0, u1 = -full, full

    info.update({
        "thickness": thick,
        "period": period,
        "block_w": u1 - u0,
        "block_h": extent
    })

    for k in range(count):
        vc = v_mid + (k - (count - 1) / 2.0) * period

        bars[
            (U >= u0) & (U <= u1) &
            (V >= vc - thick / 2.0) &
            (V <= vc + thick / 2.0)
        ] = 1.0

    return bars, info


def _composite(img_np, bars, rgb, opacity, feather):
    m = bars.astype(np.float32)

    if feather > 0 and _HAS_CV2:
        k = int(feather) * 2 + 1

        m = cv2.GaussianBlur(m, (k, k), 0)
        m = np.clip(m, 0.0, 1.0)

    m = m * float(opacity)

    c = img_np.shape[-1]

    if c == 1:
        col = np.array([rgb[0]], dtype=np.float32)
    elif c >= 3:
        col = np.array(list(rgb) + [1.0] * (c - 3), dtype=np.float32)
    else:
        col = np.array(list(rgb)[:c], dtype=np.float32)

    out = (
        img_np * (1.0 - m[..., None]) +
        col.reshape(1, 1, -1) * m[..., None]
    )

    if c == 4:
        out[..., 3] = img_np[..., 3]

    return np.clip(out, 0.0, 1.0), m


# --------------------------------------------------------------------------
# node
# --------------------------------------------------------------------------

class BarCensorRegions:
    """Censor regions with parallel solid-color bars."""

    CATEGORY = "mask/▬BarCensorRegions"

    RETURN_TYPES = ("IMAGE", "MASK", "STRING")
    RETURN_NAMES = ("image", "censor_mask", "info")

    FUNCTION = "apply_censor"

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "image": ("IMAGE",),

                "bar_count": (
                    "INT",
                    {"default": 1, "min": 1, "max": 32, "step": 1}
                ),

                "region_mode": (
                    ["whole_mask", "separate_regions"],
                ),

                "min_region_area": (
                    "INT",
                    {"default": 20, "min": 1, "max": 1000000, "step": 1}
                ),

                "max_regions": (
                    "INT",
                    {"default": 8, "min": 1, "max": 64, "step": 1}
                ),

                "angle_mode": (
                    [
                        "auto_rect",
                        "auto_pca",
                        "horizontal",
                        "vertical",
                        "diagonal_down",
                        "diagonal_up",
                        "manual"
                    ],
                ),

                "angle": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": -180.0,
                        "max": 180.0,
                        "step": 0.5
                    }
                ),

                "bar_orientation": (
                    ["along_axis", "across_axis", "axis_plus_offset"],
                ),

                "axis_offset": (
                    "FLOAT",
                    {
                        "default": 0.0,
                        "min": -180.0,
                        "max": 180.0,
                        "step": 0.5
                    }
                ),

                "bar_shape": (
                    ["rectangle", "conform_mask"],
                ),

                "thickness_mode": (
                    ["auto", "manual"],
                ),

                "thickness_ratio": (
                    "FLOAT",
                    {
                        "default": 0.8,
                        "min": 0.05,
                        "max": 1.0,
                        "step": 0.01
                    }
                ),

                "bar_thickness": (
                    "INT",
                    {"default": 24, "min": 1, "max": 1024, "step": 1}
                ),

                "length_mode": (
                    ["fit_region", "full_image"],
                ),

                "length_overflow": (
                    "INT",
                    {"default": 8, "min": 0, "max": 512, "step": 1}
                ),

                "color": (
                    ["black", "white", "gray", "custom"],
                ),

                "custom_color": (
                    "STRING",
                    {"default": "#000000"}
                ),

                "opacity": (
                    "FLOAT",
                    {
                        "default": 1.0,
                        "min": 0.0,
                        "max": 1.0,
                        "step": 0.01
                    }
                ),

                "feather": (
                    "INT",
                    {"default": 1, "min": 0, "max": 32, "step": 1}
                ),
            },

            "optional": {
                "mask": ("MASK",),

                "invert_mask": (
                    "BOOLEAN",
                    {"default": False}
                ),

                "region_expand": (
                    "INT",
                    {"default": 4, "min": 0, "max": 256, "step": 1}
                ),
            },
        }

    def apply_censor(
        self,
        image,
        bar_count,
        region_mode,
        min_region_area,
        max_regions,
        angle_mode,
        angle,
        bar_orientation,
        axis_offset,
        bar_shape,
        thickness_mode,
        thickness_ratio,
        bar_thickness,
        length_mode,
        length_overflow,
        color,
        custom_color,
        opacity,
        feather,
        mask=None,
        invert_mask=False,
        region_expand=4
    ):
        try:
            b, h, w, c = image.shape

            rgb = _parse_color(color, custom_color)

            out_imgs = []
            out_masks = []
            infos = []

            for i in range(b):

                img_np = (
                    image[i]
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(np.float32)
                )

                cur_mask = mask[i] if mask is not None else None

                region = _region_from_mask(
                    cur_mask,
                    h,
                    w,
                    invert_mask
                )

                # Split the input mask into independent regions.
                if region_mode == "separate_regions":
                    regions = _split_regions(
                        region,
                        min_area=min_region_area,
                        max_regions=max_regions
                    )
                else:
                    regions = [region]

                # Generate all bar groups independently.
                combined_bars = np.zeros(
                    (h, w),
                    dtype=np.float32
                )

                region_infos = []

                for region_index, current_region in enumerate(
                    regions,
                    start=1
                ):

                    axis, ang_src = _resolve_angle(
                        current_region,
                        angle_mode,
                        angle
                    )

                    ang = _apply_orientation(
                        axis,
                        bar_orientation,
                        axis_offset
                    )

                    current_bars, info = build_bar_mask(
                        current_region,
                        ang,
                        bar_count,
                        bar_thickness,
                        bar_shape,
                        length_mode,
                        length_overflow,
                        region_expand,
                        thickness_mode,
                        thickness_ratio
                    )

                    # Merge this region's bars with the previous ones.
                    combined_bars = np.maximum(
                        combined_bars,
                        current_bars
                    )

                    region_infos.append(
                        "Region {}: axis = {:.1f} deg [{}] + {} -> "
                        "bar angle = {:.1f} deg | bars = {} | "
                        "block = {:.0f} x {:.0f} px | "
                        "period = {:.1f} px | "
                        "thickness = {:.1f} px [{}]".format(
                            region_index,
                            axis,
                            ang_src,
                            bar_orientation,
                            ang,
                            max(1, int(bar_count)),
                            info["block_w"],
                            info["block_h"],
                            info["period"],
                            info["thickness"],
                            thickness_mode
                        )
                    )

                # Composite all generated bars onto the image once.
                res, m = _composite(
                    img_np,
                    combined_bars,
                    rgb,
                    opacity,
                    feather
                )

                out_imgs.append(torch.from_numpy(res).float())
                out_masks.append(torch.from_numpy(m).float())

                infos.append(
                    "Processed {} region(s)\n{}".format(
                        len(regions),
                        "\n".join(region_infos)
                    )
                )

            return (
                torch.stack(out_imgs, dim=0),
                torch.stack(out_masks, dim=0),
                "\n".join(infos)
            )

        except Exception:
            # Preserve the original passthrough behaviour on failure.
            if mask is not None:
                return (
                    image,
                    mask,
                    "BarCensorRegions: failed, passthrough"
                )

            zero = torch.zeros(
                (
                    image.shape[0],
                    image.shape[1],
                    image.shape[2]
                ),
                dtype=torch.float32
            )

            return (
                image,
                zero,
                "BarCensorRegions: failed, passthrough"
            )


NODE_CLASS_MAPPINGS = {
    "BarCensorRegions": BarCensorRegions,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "BarCensorRegions": "Bar Censor (Parallel Bars)",
}
