from .barcensorregions import BarCensorRegions
from .mask_merge import MaskMerge

NODE_CLASS_MAPPINGS = {
    "BarCensorRegions": BarCensorRegions,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "BarCensorRegions": "Bar Censor Regions (Parallel Bars)",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS",
           "BarCensorRegions"]
