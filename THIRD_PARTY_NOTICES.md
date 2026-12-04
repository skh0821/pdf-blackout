# Third-party components

The MIT License in LICENSE covers the source code in this repository
(app.py, blackout_core.py, preview_window.py, theme.py, win_dnd.py and the
batch files).

The Windows executable published in Releases (pdf-blackout.exe) also bundles:

- PyMuPDF 1.28.2 / MuPDF (Artifex Software, Inc.) — GNU Affero General Public
  License v3.0. https://github.com/pymupdf/PyMuPDF
- Python 3.14 (Python Software Foundation License) and Tcl/Tk (BSD-style
  license), packaged with PyInstaller (GPL with a bootloader exception that
  permits distributing the packaged program).

Because PyMuPDF is AGPL-3.0, the executable as a whole is distributed under the
terms of the GNU AGPL v3.0. The complete source code needed to build it is this
repository; build it with exe_만들기.bat.
