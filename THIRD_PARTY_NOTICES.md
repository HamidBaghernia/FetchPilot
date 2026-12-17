# Third-party software

This source distribution does not bundle third-party executables or Python packages. `requirements.txt` installs dependencies from PyPI, and FFmpeg/FFprobe and Deno are installed separately for video downloads. Each upstream project retains its own license and notices; consult its source distribution and installed package metadata. The MIT license here applies to FetchPilot's own code and assets, not these projects.

| Project | Upstream |
| --- | --- |
| Python / Tkinter | https://www.python.org/ |
| Tcl/Tk | https://www.tcl.tk/ |
| yt-dlp (including optional dependencies and EJS) | https://github.com/yt-dlp/yt-dlp |
| gallery-dl (Instagram media backend, GPL-2.0) | https://github.com/mikf/gallery-dl |
| Requests | https://github.com/psf/requests |
| PySocks | https://github.com/Anorov/PySocks |
| Beautiful Soup | https://www.crummy.com/software/BeautifulSoup/ |
| tinycss2 | https://github.com/Kozea/tinycss2 |
| FFmpeg / FFprobe | https://ffmpeg.org/legal.html |
| Deno | https://github.com/denoland/deno |

Transitive dependencies may have additional notices. Anyone distributing a compiled or bundled release should review all applicable license and redistribution obligations, especially those of the selected FFmpeg build.

Optional build dependency: [PyInstaller](https://pyinstaller.org/) (see upstream license and bootloader exception).
