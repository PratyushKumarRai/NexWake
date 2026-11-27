"""
NexWake Icon Generator
Generates assets/icons/nexwake.svg, assets/icons/nexwake.ico (16, 32, 64, 128, 256),
assets/icons/nexwake_256.png, and favicon.ico.
"""

import os
import struct
from pathlib import Path
from PySide6.QtGui import QImage, QPainter, QColor, QPainterPath, QPen, QBrush
from PySide6.QtCore import Qt, QPointF, QByteArray, QBuffer, QIODevice

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="100%" height="100%">
  <defs>
    <linearGradient id="grad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#3B82F6"/>
      <stop offset="100%" stop-color="#1D4ED8"/>
    </linearGradient>
  </defs>
  <!-- Circle Base -->
  <circle cx="256" cy="256" r="240" fill="url(#grad)"/>
  <!-- Inner Ring Subtle Highlight -->
  <circle cx="256" cy="256" r="232" fill="none" stroke="#60A5FA" stroke-width="6" stroke-opacity="0.6"/>
  <!-- Lightning Bolt -->
  <path d="M280 48 L140 272 L248 272 L220 464 L376 232 L268 232 Z" fill="#FFFFFF"/>
</svg>"""

def main():
    icons_dir = Path("assets/icons")
    icons_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write SVG
    svg_path = icons_dir / "nexwake.svg"
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(SVG_CONTENT)
    print(f"Generated {svg_path}")

    # 2. Render PNG frames for ICO
    sizes = [256, 128, 64, 32, 16]
    png_blobs = []

    for size in sizes:
        img = QImage(size, size, QImage.Format_ARGB32_Premultiplied)
        img.fill(Qt.transparent)
        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        # Draw circle
        r = size * 0.46
        cx = size / 2.0
        cy = size / 2.0
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor("#2563EB")))
        painter.drawEllipse(QPointF(cx, cy), r, r)

        # Draw border
        pen = QPen(QColor("#60A5FA"))
        pen.setWidthF(max(1.0, size * 0.025))
        painter.setPen(pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QPointF(cx, cy), r, r)

        # Draw lightning bolt scaled to size
        scale = size / 512.0
        path = QPainterPath()
        path.moveTo(280 * scale, 56 * scale)
        path.lineTo(150 * scale, 272 * scale)
        path.lineTo(252 * scale, 272 * scale)
        path.lineTo(228 * scale, 456 * scale)
        path.lineTo(370 * scale, 236 * scale)
        path.lineTo(268 * scale, 236 * scale)
        path.closeSubpath()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(QColor("#FFFFFF")))
        painter.drawPath(path)
        painter.end()

        buf = QByteArray()
        qbuf = QBuffer(buf)
        qbuf.open(QIODevice.WriteOnly)
        img.save(qbuf, "PNG")
        png_blobs.append(bytes(buf.data()))

        if size == 256:
            img.save(str(icons_dir / "nexwake_256.png"), "PNG")

    # 3. Build multi-resolution Windows ICO
    num_images = len(sizes)
    header = struct.pack("<HHH", 0, 1, num_images)
    offset = 6 + 16 * num_images
    entries = []
    for i, size in enumerate(sizes):
        width_byte = 0 if size == 256 else size
        height_byte = 0 if size == 256 else size
        blob = png_blobs[i]
        entry = struct.pack("<BBBBHHII", width_byte, height_byte, 0, 0, 1, 32, len(blob), offset)
        entries.append(entry)
        offset += len(blob)

    ico_data = header + b"".join(entries) + b"".join(png_blobs)
    ico_path = icons_dir / "nexwake.ico"
    with open(ico_path, "wb") as f:
        f.write(ico_data)
    print(f"Generated multi-size ICO: {ico_path} ({len(ico_data)} bytes)")

    fav_path = icons_dir / "favicon.ico"
    with open(fav_path, "wb") as f:
        f.write(ico_data)
    print(f"Generated favicon: {fav_path}")

    # Copy to laptop assets as well
    laptop_icons_dir = Path("laptop/assets/icons")
    laptop_icons_dir.mkdir(parents=True, exist_ok=True)
    with open(laptop_icons_dir / "nexwake.ico", "wb") as f:
        f.write(ico_data)
    with open(laptop_icons_dir / "nexwake.svg", "w", encoding="utf-8") as f:
        f.write(SVG_CONTENT)
    print(f"Copied icons to {laptop_icons_dir}")

if __name__ == "__main__":
    main()
