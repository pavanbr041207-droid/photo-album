"""Print-quality Indian-style photo album generator for Facet.

Quality rules (see album/README.md):
  * JPEG / PNG go into the PDF byte-for-byte (no re-encode, no downscale).
  * HEIC/HEIF cannot live in a PDF, so they are decoded once and written at
    JPEG q98 4:4:4 (or lossless PNG with --heic-lossless).
  * Cropping is a PDF clip, never a pixel re-encode.
  * Videos and unsupported files are skipped with a clear report.
"""
__version__ = "0.1.0"
