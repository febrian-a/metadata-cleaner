# Third-Party Notices & Licenses

Metadata Cleaner bundles or depends on the following open-source projects. No `nonfree` binaries are used or permitted.

| Component | Version (Pinned) | License | Source / Homepage |
|---|---|---|---|
| Python | 3.12 x64 (Windows build) / 3.11+ | PSF-2.0 | https://www.python.org/ |
| PySide6 / Shiboken6 / Qt6 | 6.12.1 | LGPL-3.0-only | https://doc.qt.io/qtforpython-6/ |
| pikepdf | 10.21.0 | MPL-2.0 | https://pikepdf.readthedocs.io/ |
| qpdf (via pikepdf wheel) | Bundled in wheel | Apache-2.0 | https://qpdf.sourceforge.io/ |
| Pillow | 13.0.0 | MIT-CMU | https://pillow.readthedocs.io/ |
| Mutagen | 1.48.1 | GPL-2.0-or-later | https://mutagen.readthedocs.io/ |
| defusedxml | 0.7.1 | PSF-2.0 | https://github.com/tiran/defusedxml |
| lxml | 5.3.1 | BSD-3-Clause | https://lxml.de/ |
| ExifTool (Windows 64-bit) | 13.72 | Artistic-1.0-Perl OR GPL-1.0-or-later | https://exiftool.org/ |
| FFmpeg / FFprobe (BtbN LGPL win64) | n8.1-lgpl-win64 | LGPL-2.1-or-later | https://github.com/BtbN/FFmpeg-Builds |
| c2patool (optional) | v0.29.1 | Apache-2.0 OR MIT | https://github.com/contentauth/c2patool |
| PyInstaller (build tool only) | 6.22.3 | GPL-2.0-or-later with bootloader exception | https://www.pyinstaller.org/ |

## License Compliance Notes for Distribution

- **FFmpeg**: The build script (`scripts/fetch_tools.ps1`) specifically selects the **LGPL** static Windows x64 build (never `nonfree`) and copies `LICENSE.txt` into `tools/ffmpeg/`.
- **Mutagen (GPL-2.0-or-later)** & **PySide6 (LGPL-3.0)**: When redistributing compiled portable packages, keep `THIRD_PARTY_NOTICES.md` in `licenses/` and provide access to the corresponding source code (`MetadataCleaner_Source.zip`) as required by GPL/LGPL obligations.
- **Icons**: Monoline SVG icons in `src/metadata_cleaner/assets/icons/` are minimal custom/ISC-compatible geometric SVGs bundled locally with zero remote fetches.
