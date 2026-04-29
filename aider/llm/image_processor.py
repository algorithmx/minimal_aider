"""Image size and token-cost calculations."""

import math

from PIL import Image


class ImageProcessor:
    """Calculate image dimensions and Anthropic tile-based token costs."""

    @staticmethod
    def get_size(fname):
        """Get image dimensions."""
        with Image.open(fname) as img:
            return img.size

    @staticmethod
    def count_tokens(fname):
        """Calculate token cost for an image using Anthropic tile heuristic."""
        width, height = ImageProcessor.get_size(fname)

        max_dimension = max(width, height)
        if max_dimension > 2048:
            scale_factor = 2048 / max_dimension
            width = int(width * scale_factor)
            height = int(height * scale_factor)

        min_dimension = min(width, height)
        scale_factor = 768 / min_dimension
        width = int(width * scale_factor)
        height = int(height * scale_factor)

        tiles_width = math.ceil(width / 512)
        tiles_height = math.ceil(height / 512)
        num_tiles = tiles_width * tiles_height

        token_cost = num_tiles * 170 + 85
        return token_cost
