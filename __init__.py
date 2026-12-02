from .barcensorregions import BarCensorRegions

NODE_CLASS_MAPPINGS = {
    "BarCensorRegions": BarCensorRegions,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "BarCensorRegions": "Bar Censor Regions",
}

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS",
           "BarCensorRegions"]
