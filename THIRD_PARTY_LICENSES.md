# Third-party software in HoneyCAD

HoneyCAD (GPL-3.0-or-later with the HoneyCAD add-on exception, see `LICENSE` and `ADDON-EXCEPTION.md`) contains the following third-party components. Each keeps its own license; the full license texts are in the folder `licenses`.
Deutsch: HoneyCAD enthält die folgenden fremden Bausteine. Jeder behält seine eigene Lizenz; die vollständigen Lizenztexte liegen im Ordner `licenses`.

Source code of the components under the GNU LGPL / GPL (OCCT, GEOS, LibRaw, FreeImage) is published next to the program (folder `third_party/sources` of the HoneyCAD release).

| Component | Version | License | Origin |
|---|---|---|---|
| autocfg (Rust crate) | 1.5.1 | Apache-2.0 OR MIT | https://crates.io/crates/autocfg |
| backports.strenum | 1.2.8 | MIT License | https://github.com/clbarnes/backports.strenum |
| cffi | 2.0.0 | MIT | https://cffi.readthedocs.io/ |
| chardet | 7.4.3 | 0BSD | https://github.com/chardet/chardet |
| charset-normalizer | 3.4.4 | MIT | https://github.com/jawah/charset_normalizer/blob/master/CHANGELOG.md |
| colorama | 0.4.6 | BSD License | https://github.com/tartley/colorama |
| Cython | 3.2.9 | Apache-2.0 | https://github.com/cython/cython |
| defusedxml | 0.7.1 | Python Software Foundation License | https://github.com/tiran/defusedxml |
| Depth Anything V2 Small (AI model for "Relief from image", ONNX file fp16) | V2 Small | Apache-2.0 | https://github.com/DepthAnything/Depth-Anything-V2 (ONNX: https://huggingface.co/onnx-community/depth-anything-v2-small) |
| Fonts Archivo Black, Comic Relief, Liberation Sans/Mono | see files | OFL-1.1 | see assets/schriften/LIESMICH.txt |
| FreeImage | 3.18.0 source; the bundled DLL carries no version | GPL-3.0 (FreeImage is offered under GPL-2.0, GPL-3.0 or the FreeImage Public License 1.0; HoneyCAD uses it under the GPL-3.0) | https://freeimage.sourceforge.io |
| FreeType | 2.12.1 | FTL (FreeType License) | https://freetype.org |
| GEOS (in Shapely.libs) | 3.13.1 | LGPL-2.1-or-later | https://libgeos.org |
| gitdb | 4.0.12 | BSD License | https://github.com/gitpython-developers/gitdb |
| GitPython | 3.1.50 | BSD-3-Clause | https://github.com/gitpython-developers/GitPython |
| glcontext | 3.1.0 | MIT License | https://github.com/moderngl/glcontext |
| heck (Rust crate) | 0.5.0 | MIT OR Apache-2.0 | https://crates.io/crates/heck |
| Imath | not marked in the DLL | BSD-3-Clause | https://github.com/AcademySoftwareFoundation/Imath |
| indoc (Rust crate) | 2.0.8 | MIT OR Apache-2.0 | https://crates.io/crates/indoc |
| Jinja2 | 3.1.6 | BSD License | https://jinja.palletsprojects.com/changes/ |
| lazy_loader | 0.4 | BSD License | https://scientific-python.org/specs/spec-0001/ |
| LERC | not marked in the DLL | Apache-2.0 | https://github.com/Esri/lerc |
| libc (Rust crate) | 0.2.191 | MIT OR Apache-2.0 | https://crates.io/crates/libc |
| libdeflate | not marked in the DLL | MIT | https://github.com/ebiggers/libdeflate |
| libjpeg-turbo (jpeg8) | 3.1.4.1 | IJG AND BSD-3-Clause AND Zlib | https://libjpeg-turbo.org |
| libpng | 1.6.58 | libpng-2.0 | http://www.libpng.org/pub/png/libpng.html |
| LibRaw | 0.21.5 | LGPL-2.1 or CDDL-1.0 (HoneyCAD uses it under the LGPL-2.1) | https://www.libraw.org |
| LibTIFF | 4.7.1 | libtiff | https://libtiff.gitlab.io/libtiff/ |
| libwebp (libwebp, libwebpmux, libsharpyuv) | not marked in the DLL | BSD-3-Clause (with additional patent grant) | https://chromium.googlesource.com/webm/libwebp |
| Little CMS | 2.19 | MIT | https://www.littlecms.com |
| llvmlite | 0.48.0 | BSD-2-Clause AND Apache-2.0 WITH LLVM-exception | https://github.com/numba/llvmlite |
| manifold3d | 3.5.4 | Apache Software License | https://github.com/elalish/manifold |
| MarkupSafe | 3.0.3 | BSD-3-Clause | https://palletsprojects.com/donate |
| matrixmultiply (Rust crate) | 0.3.11 | MIT/Apache-2.0 | https://crates.io/crates/matrixmultiply |
| memoffset (Rust crate) | 0.9.1 | MIT | https://crates.io/crates/memoffset |
| moderngl | 5.13.0 | MIT License | https://github.com/moderngl/moderngl/ |
| ndarray (Rust crate) | 0.16.1 | MIT OR Apache-2.0 | https://crates.io/crates/ndarray |
| num-complex (Rust crate) | 0.4.6 | MIT OR Apache-2.0 | https://crates.io/crates/num-complex |
| num-integer (Rust crate) | 0.1.47 | MIT OR Apache-2.0 | https://crates.io/crates/num-integer |
| num-traits (Rust crate) | 0.2.19 | MIT OR Apache-2.0 | https://crates.io/crates/num-traits |
| numba | 0.66.0 | BSD License | https://numba.pydata.org |
| numpy | 2.2.6 | BSD License | https://numpy.org |
| numpy (Rust crate) | 0.25.0 | BSD-2-Clause | https://crates.io/crates/numpy |
| OCP (Python bindings for OCCT, package cadquery-ocp-novtk) | 7.9.3.1.1 | Apache-2.0 | https://github.com/CadQuery/OCP |
| once_cell (Rust crate) | 1.21.4 | MIT OR Apache-2.0 | https://crates.io/crates/once_cell |
| onnxruntime | 1.26.0 | MIT License | https://onnxruntime.ai |
| Open CASCADE Technology (OCCT) | 7.9.3 | LGPL-2.1-only WITH OCCT-exception-1.0 | https://github.com/Open-Cascade-SAS/OCCT |
| OpenEXR (OpenEXR, OpenEXRCore, Iex, IlmThread) | 3.4.12 | BSD-3-Clause | https://github.com/AcademySoftwareFoundation/openexr |
| OpenJPEG | 2.5.4 | BSD-2-Clause | https://github.com/uclouvain/openjpeg |
| OpenJPH | 0.27.3 | BSD-2-Clause | https://github.com/aous72/OpenJPH |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | https://packaging.pypa.io/ |
| pillow | 12.2.0 | MIT-CMU | https://pillow.readthedocs.io/en/stable/releasenotes/index.html |
| proc-macro2 (Rust crate) | 1.0.107 | MIT OR Apache-2.0 | https://crates.io/crates/proc-macro2 |
| psutil | 5.9.5 | BSD License | https://github.com/giampaolo/psutil |
| pycparser | 2.23 | BSD License | https://github.com/eliben/pycparser |
| pyelftools | 0.33 | Public Domain | https://github.com/eliben/pyelftools |
| Pygments | 2.19.2 | BSD License | https://pygments.org |
| PyInstaller (start program of HoneyCAD.exe) | 6.17.0 | GPL-2.0-or-later WITH Bootloader-exception | https://pyinstaller.org |
| pyo3 (Rust crate) | 0.25.1 | MIT OR Apache-2.0 | https://crates.io/crates/pyo3 |
| pyo3-build-config (Rust crate) | 0.25.1 | MIT OR Apache-2.0 | https://crates.io/crates/pyo3-build-config |
| pyo3-ffi (Rust crate) | 0.25.1 | MIT OR Apache-2.0 | https://crates.io/crates/pyo3-ffi |
| pyo3-macros (Rust crate) | 0.25.1 | MIT OR Apache-2.0 | https://crates.io/crates/pyo3-macros |
| pyo3-macros-backend (Rust crate) | 0.25.1 | MIT OR Apache-2.0 | https://crates.io/crates/pyo3-macros-backend |
| Python | 3.13.7 | PSF-2.0 (with notices of bundled software) | https://www.python.org |
| pywin32 | 311 | BSD-3-Clause style (License.txt of win32 and Pythonwin; package metadata: PSF) | https://github.com/mhammond/pywin32 |
| PyYAML | 6.0.3 | MIT License | https://github.com/yaml/pyyaml |
| quote (Rust crate) | 1.0.47 | MIT OR Apache-2.0 | https://crates.io/crates/quote |
| rawpointer (Rust crate) | 0.2.1 | MIT/Apache-2.0 | https://crates.io/crates/rawpointer |
| rustc-hash (Rust crate) | 2.1.3 | Apache-2.0 OR MIT | https://crates.io/crates/rustc-hash |
| rustversion (Rust crate) | 1.0.23 | MIT OR Apache-2.0 | https://crates.io/crates/rustversion |
| scikit-image | 0.26.0 | BSD License | https://scikit-image.org |
| scipy | 1.16.3 | BSD License | https://scipy.org/ |
| setuptools | 81.0.0 | MIT | https://github.com/pypa/setuptools |
| shapely | 2.1.2 | BSD License | https://shapely.readthedocs.io/ |
| smmap | 5.0.3 | BSD License | https://github.com/gitpython-developers/smmap |
| syn (Rust crate) | 2.0.119 | MIT OR Apache-2.0 | https://crates.io/crates/syn |
| target-lexicon (Rust crate) | 0.13.6 | Apache-2.0 WITH LLVM-exception | https://crates.io/crates/target-lexicon |
| Tcl/Tk | 8.6 | TCL | https://www.tcl-lang.org |
| threadpoolctl | 3.6.0 | BSD License | https://github.com/joblib/threadpoolctl |
| typing_extensions | 4.16.0 | PSF-2.0 | https://github.com/python/typing_extensions/issues |
| unicode-ident (Rust crate) | 1.0.27 | (MIT OR Apache-2.0) AND Unicode-3.0 | https://crates.io/crates/unicode-ident |
| unindent (Rust crate) | 0.2.4 | MIT OR Apache-2.0 | https://crates.io/crates/unindent |
| wheel | 0.48.0 | MIT | https://wheel.readthedocs.io/en/stable/news.html |
| XZ Utils (liblzma) | 5.8.3 | 0BSD | https://tukaani.org/xz/ |
| zlib | 1.3.2 | Zlib | https://zlib.net |
| Zstandard | 1.5.7 | BSD-3-Clause | https://github.com/facebook/zstd |

- Microsoft Visual C++ runtime and Universal C runtime (msvcp140*.dll, vcruntime140*.dll, vcomp140*.dll, ucrtbase.dll, api-ms-win-*.dll): redistributable files of Microsoft Visual Studio / the Windows SDK, distributed under the Microsoft license terms for redistributable code. They are system libraries in the sense of section 1 of the GNU GPL v3.

## Details

### autocfg (Rust crate) 1.5.1
- License: Apache-2.0 OR MIT
- Origin: https://crates.io/crates/autocfg
- License texts: `licenses/autocfg/LICENSE-APACHE`, `licenses/autocfg/LICENSE-MIT`

### backports.strenum 1.2.8
- License: MIT License
- Origin: https://github.com/clbarnes/backports.strenum
- License texts: `licenses/backports.strenum/LICENSE`

### cffi 2.0.0
- License: MIT
- Origin: https://cffi.readthedocs.io/
- License texts: `licenses/cffi/AUTHORS`, `licenses/cffi/LICENSE`

### chardet 7.4.3
- License: 0BSD
- Origin: https://github.com/chardet/chardet
- License texts: `licenses/chardet/LICENSE`

### charset-normalizer 3.4.4
- License: MIT
- Origin: https://github.com/jawah/charset_normalizer/blob/master/CHANGELOG.md
- License texts: `licenses/charset-normalizer/LICENSE`

### colorama 0.4.6
- License: BSD License
- Origin: https://github.com/tartley/colorama
- License texts: `licenses/colorama/LICENSE.txt`

### Cython 3.2.9
- License: Apache-2.0
- Origin: https://github.com/cython/cython
- License texts: `licenses/Cython/LICENSE.txt`, `licenses/Cython/COPYING.txt`

### defusedxml 0.7.1
- License: Python Software Foundation License
- Origin: https://github.com/tiran/defusedxml
- License texts: `licenses/defusedxml/LICENSE`

### Depth Anything V2 Small (AI model for "Relief from image", ONNX file fp16) V2 Small
- License: Apache-2.0
- Origin: https://github.com/DepthAnything/Depth-Anything-V2 (ONNX: https://huggingface.co/onnx-community/depth-anything-v2-small)
- License texts: `licenses/Depth_Anything_V2_Small/LICENSE_Depth-Anything-V2-Small.txt`

### Fonts Archivo Black, Comic Relief, Liberation Sans/Mono see files
- License: OFL-1.1
- Origin: see assets/schriften/LIESMICH.txt
- License texts: `licenses/Fonts_Archivo_Black_Comic_Relief_Liberation_Sans_Mono/OFL_ArchivoBlack.txt`, `licenses/Fonts_Archivo_Black_Comic_Relief_Liberation_Sans_Mono/OFL_ComicRelief.txt`, `licenses/Fonts_Archivo_Black_Comic_Relief_Liberation_Sans_Mono/OFL_Liberation.txt`, `licenses/Fonts_Archivo_Black_Comic_Relief_Liberation_Sans_Mono/LIESMICH.txt`

### FreeImage 3.18.0 source; the bundled DLL carries no version
- License: GPL-3.0 (FreeImage is offered under GPL-2.0, GPL-3.0 or the FreeImage Public License 1.0; HoneyCAD uses it under the GPL-3.0)
- Origin: https://freeimage.sourceforge.io
- License texts: `licenses/FreeImage/license-gplv3.txt`, `licenses/FreeImage/license-fi.txt`
- Note: Source code: third_party/sources/FreeImage3180.zip (published next to the program).

### FreeType 2.12.1
- License: FTL (FreeType License)
- Origin: https://freetype.org
- License texts: `licenses/FreeType/FTL.TXT`, `licenses/FreeType/LICENSE.TXT`
- Note: Portions of this software are copyright (C) The FreeType Project (www.freetype.org). All rights reserved.

### GEOS (in Shapely.libs) 3.13.1
- License: LGPL-2.1-or-later
- Origin: https://libgeos.org
- License texts: `licenses/GEOS/COPYING`
- Note: Source code: third_party/sources/geos-3.13.1.tar.bz2 (published next to the program).

### gitdb 4.0.12
- License: BSD License
- Origin: https://github.com/gitpython-developers/gitdb
- License texts: `licenses/gitdb/AUTHORS`, `licenses/gitdb/LICENSE`

### GitPython 3.1.50
- License: BSD-3-Clause
- Origin: https://github.com/gitpython-developers/GitPython
- License texts: `licenses/GitPython/AUTHORS`, `licenses/GitPython/LICENSE`

### glcontext 3.1.0
- License: MIT License
- Origin: https://github.com/moderngl/glcontext
- License texts: `licenses/glcontext/LICENSE`

### heck (Rust crate) 0.5.0
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/heck
- License texts: `licenses/heck/LICENSE-APACHE`, `licenses/heck/LICENSE-MIT`

### Imath not marked in the DLL
- License: BSD-3-Clause
- Origin: https://github.com/AcademySoftwareFoundation/Imath
- License texts: `licenses/Imath/LICENSE.md`

### indoc (Rust crate) 2.0.8
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/indoc
- License texts: `licenses/indoc/LICENSE-APACHE`, `licenses/indoc/LICENSE-MIT`

### Jinja2 3.1.6
- License: BSD License
- Origin: https://jinja.palletsprojects.com/changes/
- License texts: `licenses/Jinja2/LICENSE.txt`

### lazy_loader 0.4
- License: BSD License
- Origin: https://scientific-python.org/specs/spec-0001/
- License texts: `licenses/lazy_loader/LICENSE.md`

### LERC not marked in the DLL
- License: Apache-2.0
- Origin: https://github.com/Esri/lerc
- License texts: `licenses/LERC/LICENSE`, `licenses/LERC/NOTICE`

### libc (Rust crate) 0.2.191
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/libc
- License texts: `licenses/libc/LICENSE-APACHE`, `licenses/libc/LICENSE-MIT`

### libdeflate not marked in the DLL
- License: MIT
- Origin: https://github.com/ebiggers/libdeflate
- License texts: `licenses/libdeflate/COPYING`

### libjpeg-turbo (jpeg8) 3.1.4.1
- License: IJG AND BSD-3-Clause AND Zlib
- Origin: https://libjpeg-turbo.org
- License texts: `licenses/libjpeg-turbo/LICENSE.md`, `licenses/libjpeg-turbo/README.ijg`
- Note: This software is based in part on the work of the Independent JPEG Group.

### libpng 1.6.58
- License: libpng-2.0
- Origin: http://www.libpng.org/pub/png/libpng.html
- License texts: `licenses/libpng/LICENSE`

### LibRaw 0.21.5
- License: LGPL-2.1 or CDDL-1.0 (HoneyCAD uses it under the LGPL-2.1)
- Origin: https://www.libraw.org
- License texts: `licenses/LibRaw/LICENSE.LGPL`, `licenses/LibRaw/LICENSE.CDDL`, `licenses/LibRaw/COPYRIGHT`
- Note: Source code: third_party/sources/LibRaw-0.21.5.tar.gz (published next to the program).

### LibTIFF 4.7.1
- License: libtiff
- Origin: https://libtiff.gitlab.io/libtiff/
- License texts: `licenses/LibTIFF/LICENSE.md`

### libwebp (libwebp, libwebpmux, libsharpyuv) not marked in the DLL
- License: BSD-3-Clause (with additional patent grant)
- Origin: https://chromium.googlesource.com/webm/libwebp
- License texts: `licenses/libwebp/COPYING`, `licenses/libwebp/PATENTS`

### Little CMS 2.19
- License: MIT
- Origin: https://www.littlecms.com
- License texts: `licenses/Little_CMS/LICENSE`

### llvmlite 0.48.0
- License: BSD-2-Clause AND Apache-2.0 WITH LLVM-exception
- Origin: https://github.com/numba/llvmlite
- License texts: `licenses/llvmlite/LICENSE`, `licenses/llvmlite/LICENSE.thirdparty`

### manifold3d 3.5.4
- License: Apache Software License
- Origin: https://github.com/elalish/manifold
- License texts: `licenses/manifold3d/AUTHORS`, `licenses/manifold3d/LICENSE`

### MarkupSafe 3.0.3
- License: BSD-3-Clause
- Origin: https://palletsprojects.com/donate
- License texts: `licenses/MarkupSafe/LICENSE.txt`

### matrixmultiply (Rust crate) 0.3.11
- License: MIT/Apache-2.0
- Origin: https://crates.io/crates/matrixmultiply
- License texts: `licenses/matrixmultiply/LICENSE-APACHE`, `licenses/matrixmultiply/LICENSE-MIT`

### memoffset (Rust crate) 0.9.1
- License: MIT
- Origin: https://crates.io/crates/memoffset
- License texts: `licenses/memoffset/LICENSE`

### moderngl 5.13.0
- License: MIT License
- Origin: https://github.com/moderngl/moderngl/
- License texts: `licenses/moderngl/LICENSE`

### ndarray (Rust crate) 0.16.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/ndarray
- License texts: `licenses/ndarray/LICENSE-APACHE`, `licenses/ndarray/LICENSE-MIT`

### num-complex (Rust crate) 0.4.6
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/num-complex
- License texts: `licenses/num-complex/LICENSE-APACHE`, `licenses/num-complex/LICENSE-MIT`

### num-integer (Rust crate) 0.1.47
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/num-integer
- License texts: `licenses/num-integer/LICENSE-APACHE`, `licenses/num-integer/LICENSE-MIT`

### num-traits (Rust crate) 0.2.19
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/num-traits
- License texts: `licenses/num-traits/LICENSE-APACHE`, `licenses/num-traits/LICENSE-MIT`

### numba 0.66.0
- License: BSD License
- Origin: https://numba.pydata.org
- License texts: `licenses/numba/LICENSE`, `licenses/numba/LICENSES.third-party`

### numpy 2.2.6
- License: BSD License
- Origin: https://numpy.org
- License texts: `licenses/numpy/LICENSE.txt`

### numpy (Rust crate) 0.25.0
- License: BSD-2-Clause
- Origin: https://crates.io/crates/numpy
- License texts: `licenses/numpy/LICENSE`

### OCP (Python bindings for OCCT, package cadquery-ocp-novtk) 7.9.3.1.1
- License: Apache-2.0
- Origin: https://github.com/CadQuery/OCP
- License texts: `licenses/OCP/LICENSE`

### once_cell (Rust crate) 1.21.4
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/once_cell
- License texts: `licenses/once_cell/LICENSE-APACHE`, `licenses/once_cell/LICENSE-MIT`

### onnxruntime 1.26.0
- License: MIT License
- Origin: https://onnxruntime.ai
- License texts: `licenses/onnxruntime/LICENSE`, `licenses/onnxruntime/ThirdPartyNotices.txt`

### Open CASCADE Technology (OCCT) 7.9.3
- License: LGPL-2.1-only WITH OCCT-exception-1.0
- Origin: https://github.com/Open-Cascade-SAS/OCCT
- License texts: `licenses/Open_CASCADE_Technology/LICENSE_LGPL_21.txt`, `licenses/Open_CASCADE_Technology/OCCT_LGPL_EXCEPTION.txt`
- Note: HoneyCAD uses facilities provided by the Open CASCADE Technology software. Source code of this version: third_party/sources/OCCT-7_9_3.tar.gz (published next to the program).

### OpenEXR (OpenEXR, OpenEXRCore, Iex, IlmThread) 3.4.12
- License: BSD-3-Clause
- Origin: https://github.com/AcademySoftwareFoundation/openexr
- License texts: `licenses/OpenEXR/LICENSE.md`

### OpenJPEG 2.5.4
- License: BSD-2-Clause
- Origin: https://github.com/uclouvain/openjpeg
- License texts: `licenses/OpenJPEG/LICENSE`

### OpenJPH 0.27.3
- License: BSD-2-Clause
- Origin: https://github.com/aous72/OpenJPH
- License texts: `licenses/OpenJPH/LICENSE`

### packaging 26.3
- License: Apache-2.0 OR BSD-2-Clause
- Origin: https://packaging.pypa.io/
- License texts: `licenses/packaging/LICENSE`, `licenses/packaging/LICENSE.APACHE`, `licenses/packaging/LICENSE.BSD`

### pillow 12.2.0
- License: MIT-CMU
- Origin: https://pillow.readthedocs.io/en/stable/releasenotes/index.html
- License texts: `licenses/pillow/LICENSE`

### proc-macro2 (Rust crate) 1.0.107
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/proc-macro2
- License texts: `licenses/proc-macro2/LICENSE-APACHE`, `licenses/proc-macro2/LICENSE-MIT`

### psutil 5.9.5
- License: BSD License
- Origin: https://github.com/giampaolo/psutil
- License texts: `licenses/psutil/LICENSE`

### pycparser 2.23
- License: BSD License
- Origin: https://github.com/eliben/pycparser
- License texts: `licenses/pycparser/LICENSE`

### pyelftools 0.33
- License: Public Domain
- Origin: https://github.com/eliben/pyelftools
- License texts: `licenses/pyelftools/LICENSE`

### Pygments 2.19.2
- License: BSD License
- Origin: https://pygments.org
- License texts: `licenses/Pygments/AUTHORS`, `licenses/Pygments/LICENSE`

### PyInstaller (start program of HoneyCAD.exe) 6.17.0
- License: GPL-2.0-or-later WITH Bootloader-exception
- Origin: https://pyinstaller.org
- License texts: `licenses/PyInstaller/COPYING.txt`

### pyo3 (Rust crate) 0.25.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/pyo3
- License texts: `licenses/pyo3/LICENSE-APACHE`, `licenses/pyo3/LICENSE-MIT`

### pyo3-build-config (Rust crate) 0.25.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/pyo3-build-config
- License texts: `licenses/pyo3-build-config/LICENSE-APACHE`, `licenses/pyo3-build-config/LICENSE-MIT`

### pyo3-ffi (Rust crate) 0.25.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/pyo3-ffi
- License texts: `licenses/pyo3-ffi/LICENSE-APACHE`, `licenses/pyo3-ffi/LICENSE-MIT`

### pyo3-macros (Rust crate) 0.25.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/pyo3-macros
- License texts: `licenses/pyo3-macros/LICENSE-APACHE`, `licenses/pyo3-macros/LICENSE-MIT`

### pyo3-macros-backend (Rust crate) 0.25.1
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/pyo3-macros-backend
- License texts: `licenses/pyo3-macros-backend/LICENSE-APACHE`, `licenses/pyo3-macros-backend/LICENSE-MIT`

### Python 3.13.7
- License: PSF-2.0 (with notices of bundled software)
- Origin: https://www.python.org
- License texts: `licenses/Python/LICENSE.txt`

### pywin32 311
- License: BSD-3-Clause style (License.txt of win32 and Pythonwin; package metadata: PSF)
- Origin: https://github.com/mhammond/pywin32
- License texts: `licenses/pywin32/win32_License.txt`, `licenses/pywin32/Pythonwin_License.txt`

### PyYAML 6.0.3
- License: MIT License
- Origin: https://github.com/yaml/pyyaml
- License texts: `licenses/PyYAML/LICENSE`

### quote (Rust crate) 1.0.47
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/quote
- License texts: `licenses/quote/LICENSE-APACHE`, `licenses/quote/LICENSE-MIT`

### rawpointer (Rust crate) 0.2.1
- License: MIT/Apache-2.0
- Origin: https://crates.io/crates/rawpointer
- License texts: `licenses/rawpointer/LICENSE-APACHE`, `licenses/rawpointer/LICENSE-MIT`

### rustc-hash (Rust crate) 2.1.3
- License: Apache-2.0 OR MIT
- Origin: https://crates.io/crates/rustc-hash
- License texts: `licenses/rustc-hash/LICENSE-APACHE`, `licenses/rustc-hash/LICENSE-MIT`

### rustversion (Rust crate) 1.0.23
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/rustversion
- License texts: `licenses/rustversion/LICENSE-APACHE`, `licenses/rustversion/LICENSE-MIT`

### scikit-image 0.26.0
- License: BSD License
- Origin: https://scikit-image.org
- License texts: `licenses/scikit-image/LICENSE.txt`

### scipy 1.16.3
- License: BSD License
- Origin: https://scipy.org/
- License texts: `licenses/scipy/LICENSE.txt`

### setuptools 81.0.0
- License: MIT
- Origin: https://github.com/pypa/setuptools
- License texts: `licenses/setuptools/LICENSE`, `licenses/setuptools/autocommand-2.2.2.dist-info_LICENSE`, `licenses/setuptools/backports.tarfile-1.2.0.dist-info_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/jaraco.text-4.0.0.dist-info_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/LICENSE.APACHE`, `licenses/setuptools/LICENSE.BSD`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/licenses_LICENSE`, `licenses/setuptools/LICENSE.txt`, `licenses/setuptools/licenses_LICENSE`

### shapely 2.1.2
- License: BSD License
- Origin: https://shapely.readthedocs.io/
- License texts: `licenses/shapely/LICENSE.txt`, `licenses/shapely/LICENSE_GEOS`, `licenses/shapely/LICENSE_win32`

### smmap 5.0.3
- License: BSD License
- Origin: https://github.com/gitpython-developers/smmap
- License texts: `licenses/smmap/LICENSE`

### syn (Rust crate) 2.0.119
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/syn
- License texts: `licenses/syn/LICENSE-APACHE`, `licenses/syn/LICENSE-MIT`

### target-lexicon (Rust crate) 0.13.6
- License: Apache-2.0 WITH LLVM-exception
- Origin: https://crates.io/crates/target-lexicon
- License texts: `licenses/target-lexicon/LICENSE`

### Tcl/Tk 8.6
- License: TCL
- Origin: https://www.tcl-lang.org
- License texts: `licenses/Tcl_Tk/license.terms`

### threadpoolctl 3.6.0
- License: BSD License
- Origin: https://github.com/joblib/threadpoolctl
- License texts: `licenses/threadpoolctl/LICENSE`

### typing_extensions 4.16.0
- License: PSF-2.0
- Origin: https://github.com/python/typing_extensions/issues
- License texts: `licenses/typing_extensions/LICENSE`

### unicode-ident (Rust crate) 1.0.27
- License: (MIT OR Apache-2.0) AND Unicode-3.0
- Origin: https://crates.io/crates/unicode-ident
- License texts: `licenses/unicode-ident/LICENSE-APACHE`, `licenses/unicode-ident/LICENSE-MIT`, `licenses/unicode-ident/LICENSE-UNICODE`

### unindent (Rust crate) 0.2.4
- License: MIT OR Apache-2.0
- Origin: https://crates.io/crates/unindent
- License texts: `licenses/unindent/LICENSE-APACHE`, `licenses/unindent/LICENSE-MIT`

### wheel 0.48.0
- License: MIT
- Origin: https://wheel.readthedocs.io/en/stable/news.html
- License texts: `licenses/wheel/LICENSE.txt`

### XZ Utils (liblzma) 5.8.3
- License: 0BSD
- Origin: https://tukaani.org/xz/
- License texts: `licenses/XZ_Utils/COPYING`, `licenses/XZ_Utils/COPYING.0BSD`

### zlib 1.3.2
- License: Zlib
- Origin: https://zlib.net
- License texts: `licenses/zlib/LICENSE`

### Zstandard 1.5.7
- License: BSD-3-Clause
- Origin: https://github.com/facebook/zstd
- License texts: `licenses/Zstandard/LICENSE`


## 3D design used as a basis

### "NASA Fabric Hexagons" by keeeal
- License: Creative Commons Attribution (CC BY), https://creativecommons.org/licenses/by/4.0/
- Published by the designer keeeal on MakerWorld (model id US4a8556e44bdfc5)
- Used in: chain mail generator, pattern "HoneyCAD fabric" (shape of the hoops and posts; no mesh data is included)
- Changes: a star with a hub instead of the ring, thicker tubes, different pitch and plate, adjustable clearance
- Deutsch: Bügel und Pfosten des Musters „HoneyCAD-Gewebe“ sind danach gebaut und verändert (Stern statt Ring, dickeres Rohr, andere Maße).
