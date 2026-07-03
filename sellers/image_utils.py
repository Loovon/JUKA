"""
Image compression utility for JUKA.
Auto-resizes uploaded images to max 900px wide and compresses to JPEG quality 82.
Uses Pillow which is already installed.
"""
import os
from io import BytesIO
from django.core.files.base import ContentFile
from PIL import Image


MAX_WIDTH = 900
MAX_HEIGHT = 900
JPEG_QUALITY = 82


def compress_image(field_file, max_width=MAX_WIDTH, max_height=MAX_HEIGHT, quality=JPEG_QUALITY):
    """
    Resize and compress an ImageField file in-place.
    Call this in a post_save signal or model.save() override.
    Skips non-image files and already-small images.
    """
    if not field_file or not field_file.name:
        return

    try:
        field_file.seek(0)
        img = Image.open(field_file)
    except Exception:
        return

    # Skip if already small enough
    if img.width <= max_width and img.height <= max_height:
        return

    # Convert RGBA/P to RGB for JPEG compatibility
    if img.mode in ('RGBA', 'P', 'LA'):
        background = Image.new('RGB', img.size, (255, 255, 255))
        if img.mode == 'P':
            img = img.convert('RGBA')
        background.paste(img, mask=img.split()[-1] if img.mode == 'RGBA' else None)
        img = background
    elif img.mode != 'RGB':
        img = img.convert('RGB')

    # Resize maintaining aspect ratio
    img.thumbnail((max_width, max_height), Image.LANCZOS)

    # Save compressed version
    output = BytesIO()
    fmt = 'JPEG'
    img.save(output, format=fmt, quality=quality, optimize=True)
    output.seek(0)

    # Build new filename with .jpg extension
    base_name = os.path.splitext(os.path.basename(field_file.name))[0]
    new_name = base_name + '.jpg'

    # Save back to the field
    field_file.save(new_name, ContentFile(output.read()), save=False)
