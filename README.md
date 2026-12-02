# ComfyUI-BarCensor

Censor a region with **solid-color bars**, or take the mask and do other things with it

A fork of [ComfyUI-BarCensor]([https://github.com/1038lab/ComfyUI-Mosaic](https://github.com/InfinityTechnology/ComfyUI-BarCensor))

![preview](assets/preview.png)

> 中文说明：[使用说明.txt](使用说明.txt) ｜ [README_CN.md](README_CN.md)



## Nodes

Menu: `mask` → `▬BarCensorRegions`

### BarCensorRegions — `Bar Censor (Parallel Bars)`

`image + optional mask → image + censor_mask + info`

| Parameter | Values | Meaning |
|---|---|---|
| `bar_count` | 1–32 | 1 = solid block; >1 = evenly spaced parallel bars |
| `angle_mode` | `auto_rect` (default), `auto_pca`, `horizontal`, `vertical`, `diagonal_down`, `diagonal_up`, `manual` | source of the base angle. `auto_rect` fits a minimum area rectangle to the mask and uses its long side |
| `angle` | -180–180 | only used by `manual` (0 = horizontal, 90 = vertical) |
| `bar_orientation` | `along_axis` (default), `across_axis`, `axis_plus_offset` | bars along / across / offset from the region axis |
| `axis_offset` | -180–180 | offset used by `axis_plus_offset` |
| `bar_shape` | `rectangle` (default), `conform_mask` | straight-edged rotated rectangle, or follow the mask outline |
| `thickness_mode` | `auto` (default), `manual` | `auto`: thickness = period × ratio, rescales with `bar_count` |
| `thickness_ratio` | 0.05–1.0 | thickness / period (`auto`), or its upper bound (`manual`) |
| `bar_thickness` | px | fixed thickness for `manual` |
| `length_mode` | `fit_region` (default), `full_image` | bar length = region span, or span the whole image |
| `length_overflow` | px | extra length at both ends |
| `color` | `black`, `white`, `gray`, `custom` | bar color |
| `custom_color` | hex, e.g. `#1a1a1a` | used when `color = custom` |
| `opacity` | 0–1 | bar opacity |
| `feather` | px | edge softening (0 = hard, 1 ≈ anti-aliased) |
| `mask` (optional) | MASK | region to censor; without it the whole image is striped |
| `invert_mask` | bool | invert the mask |
| `region_expand` | px | grow the block (`rectangle`) or dilate the mask (`conform_mask`) |

## Installation

```bash
cd ComfyUI/custom_nodes
git clone https://github.com/InfinityTechnology/ComfyUI-BarCensor.git
```

Restart ComfyUI. Dependencies (torch, numpy, opencv-python) ship with ComfyUI.

## Tips

- `BarCensor` treats seperate mask "areas" as different regions region. Two areas in the mask touch, they will be considered as one bar.

## License

GPL-3.0 — same as the upstream project, so the two stay compatible.
