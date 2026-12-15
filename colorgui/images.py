# Copyright (c) 2026 OPPO. All rights reserved.
# Licensed under the MIT License. See LICENSE in the project root for details.

"""Screenshot helpers."""
import base64
import io
import math

from PIL import Image, ImageDraw


def to_data_url(png_bytes):
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def size(png_bytes):
    with Image.open(io.BytesIO(png_bytes)) as picture:
        return picture.size


def mark_action(png_bytes, points):
    """Draw where the action was executed. Returns the original if it has no position."""
    if not points:
        return png_bytes
    with Image.open(io.BytesIO(png_bytes)) as picture:
        base = picture.convert("RGBA")
    overlay = Image.new("RGBA", base.size, (255, 255, 255, 0))
    draw = ImageDraw.Draw(overlay)
    radius = min(base.size) * 0.1
    line = max(2, int(radius * 0.05))
    blue, yellow = (0, 0, 255, 220), (255, 255, 0, 240)

    def dot(x, y):
        r = max(3, int(radius * 0.08))
        draw.ellipse((x - r, y - r, x + r, y + r), fill=yellow)

    for x, y in points:
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(255, 0, 0, 128))
        draw.line((x - radius, y, x + radius, y), fill=blue, width=line)
        draw.line((x, y - radius, x, y + radius), fill=blue, width=line)
        dot(x, y)
    if len(points) == 2 and points[0] != points[1]:
        (x1, y1), (x2, y2) = points
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        head = min(radius * 0.6, length / 2)
        bx, by, half = x2 - ux * head, y2 - uy * head, head / 2
        draw.line((x1, y1, x2, y2), fill=blue, width=line)
        draw.polygon(((x2, y2), (bx - uy * half, by + ux * half),
                      (bx + uy * half, by - ux * half)), fill=blue)
        dot(x1, y1)
        dot(x2, y2)

    buffer = io.BytesIO()
    Image.alpha_composite(base, overlay).convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()
