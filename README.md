# OctaLab

**A MATLAB + Simulink + Compiler/Coder-style desktop IDE and compatibility layer built on top of unmodified GNU Octave, [OctaLink](https://github.com/Foadsf/octalink), and [octc](https://github.com/Foadsf/octc).**

Applying the zero-fork, isolated-profile philosophy of [FreeCAD NX-Style](https://github.com/Foadsf/freecad-nxstyle) to scientific computing, model-based design, and native deployment: there is **no fork of GNU Octave**, **no fork of OctaLink** (`vendor/octalink`), **no fork of octc** (`vendor/octc`), and **your vanilla `~/.octaverc` and Octave GUI settings are never touched**.

---

## How the `freecad-nxstyle` Abstract Architecture Maps to GNU Octave + OctaLink

| `freecad-nxstyle` (FreeCAD → Siemens NX) | **OctaLab** (GNU Octave + OctaLink → MATLAB + Simulink) |
|---|---|
| Discovers unmodified FreeCAD via `launch_nx.py` (`--list`, `--freecad`, `--reset-profile`, `--smoke-test`) | Discovers unmodified GNU Octave via `launch_octalab.py` (`--list`, `--octave`, `--reset-profile`, `--smoke-test`, `--eval`) |
| Isolated private profile (`%LOCALAPPDATA%\FreeCAD-NXStyle\profile-<ver>`), refuses overlap with vanilla config | Isolated private profile (`%LOCALAPPDATA%\OctaLab\profile-<ver>`), launches Octave with `--no-init-file` + private `octalab_init.m`, refuses overlap with `~/.config/octave` or `~/.octaverc` |
| Vendors companion FLOSS add-ons as git submodules (`vendor/freecad-strata`, `vendor/Katydid`) | Vendors unmodified [OctaLink](https://github.com/Foadsf/octalink) (`vendor/octalink`) and [octc](https://github.com/Foadsf/octc) (`vendor/octc`), plus `--install-octc` for verified SHA-256 monolithic release binaries into the isolated tools dir |
| Rebuilds UI chrome into NX Ribbon, Quick Access Bar, Command Finder, Resource Bar & Navigators | Native PyQt6 MATLAB R2024b (Light) & R2025a (Dark) Toolstrip (`HOME`, `PLOTS`, `APPS`, `EDITOR`, `SIMULINK`), Quick Access Bar, Command Finder (`Ctrl+Shift+P`), Current Folder, Editor, Live Editor, Variable Editor, Command Window, Workspace & Command History |
| Maps NX command names & workflows to real FreeCAD commands & workbenches | Maps MATLAB Toolboxes ↔ GNU Octave Forge packages (`control`, `signal`, `statistics`, `optim`, `symbolic`, `image`, `splines`, `tablicious`, ...), adds non-shadowing MATLAB compat shims (`tiledlayout`, `nexttile`, `xline`, `yline`, `sgtitle`, `exportgraphics`, `clip`, `rescale`, `normalize`, `bounds`, `contains`/`startsWith`/`endsWith`, `readmatrix`/`writematrix`), and bridges MATLAB's `simulink`, `open_system`, `sim()`, `get_param`, `set_param`, and `openvar` directly to OctaLink & OctaLab |

---

## Key Capabilities

- **Persistent GNU Octave Engine (`octalab/kernel.py`)**: Runs real GNU Octave (`octave-gui --no-gui` when available for Octave's native offscreen **Qt** figure renderer, falling back to `octave-cli` + `gnuplot`) with sentinel-framed execution, live Workspace JSON snapshots, Variable Editor 2D grid read/write, Tab completion (`completion_matches`), and clean interrupt/restart recovery.
- **Authentic MATLAB Desktop (`octalab/ui/`)**:
  - **Toolstrip Ribbon**: `HOME`, context-aware `PLOTS` gallery (enables plot types matching your selected Workspace variables), `APPS`, `EDITOR`, and `SIMULINK`.
  - **Code Editor (`.m`)**: MATLAB/Octave syntax highlighting, `%%` section shading, `F5` Run, `Ctrl+Enter` Run Section, `Ctrl+R`/`Ctrl+T` Comment/Uncomment, and clickable Breakpoint gutter (`dbstop`/`dbclear`).
  - **Live Script Editor (`.omlx`)**: Alternating Markdown text cells and runnable Octave code cells with **inline text outputs & inline figures**, plus Export to `.m` and HTML.
  - **Variable Editor**: Double-click any matrix/vector/struct/cell in Workspace (or run `openvar('A')`) to inspect and edit cells live.
  - **Docked High-DPI Figures**: Plots (`plot`, `surf`, `bode`, `step`, `tiledlayout`, `xline`, `yline`) automatically dock into zoomable Figure tabs with PNG/SVG/PDF export.
  - **Engineering Apps (`APPS` tab)**: Control System Designer (`control`), Signal Analyzer & Filter Designer (`signal`), Curve Fitter, and MATLAB↔Octave Forge Toolbox Manager — every app can generate clean `.m` scripts back into the Editor.
  - **Light & R2025a Dark Themes**: One-click switch in the Quick Access Bar.
- **MATLAB Compiler (`mcc`) & MATLAB Coder (`codegen`) via [octc](https://github.com/Foadsf/octc)**:
  - Run `python launch_octalab.py --install-octc` (or click **Apps → App Compiler → Install / Update octc**) to fetch and SHA-256-verify the monolithic `octc` binary into `%LOCALAPPDATA%\OctaLab\tools\octc\` (keeping global PATH clean).
  - Compile `.m` scripts to standalone native executables (Windows/Linux/macOS, x64/ARM64/RISC-V) or standalone C11 right from the **Editor** / **Apps** tabs, **Current Folder** context menu, or the Command Window:
    ```matlab
    mcc -m prog.m -o my_app           % standalone native executable (octc build)
    mcc -m prog.m --target linux-x64  % cross-compile static Linux ELF
    codegen prog.m -o prog.c -report  % standalone portable C11 + open in Editor
    octc doctor                       % inspect C toolchains
    ```
- **Modelica models via [JModelica](https://github.com/JModelica/JModelica)**:
  - Run `python launch_octalab.py --install-jmodelica` (or type `jmodelica install`, or click **Apps → JModelica**) to install the pinned release 2.15.0-rc1 into `%LOCALAPPDATA%\OctaLab\tools\jmodelica\`. The download is checked against a SHA-256 in the source code before it is unpacked. `--install-jmodelica FILE.whl` installs from a file for computers without internet access. An existing installation can be chosen with `--jmodelica DIR` or `OCTALAB_JMODELICA`.
  - Open a `.mo` file in the **Editor** (highlighting, `F5` compiles, simulates and plots), use the context menu of the **Current Folder**, or the Command Window:
    ```matlab
    out = simmodelica('Motor.mo', 'StopTime', 5, 'Parameters', struct('R', 2), 'Inputs', struct('v', 12));
    plot(out.tout, out.signals.w);          % out has the fields of sim(), plus out.names
    out = simmodelica('Modelica.Blocks.Continuous.FirstOrder', 'Inputs', struct('u', 'sin(2*t)'));
    compilemodelica('Motor.mo')             % writes Motor.fmu, lists inputs, outputs and parameters
    ```
  - A Modelica model or an FMU is also a **block** in Simulink diagrams, simulated together with the rest of the diagram in both engines. **Add to Simulink** puts one there, and `sim`, `open_system`, `get_param` and `set_param` work with it:
    ```matlab
    add_block('Modelica Model', 'loop/Motor', 'ModelFile', 'Motor.mo', 'R', '2');
    add_line('loop', 'Motor/w', 'Scope/1');   % ports by name or number
    set_param('loop/Motor', 'R', '3');
    ```
  - Compiling needs a C compiler: JModelica brings one on Windows; on Linux install `gcc`, `g++` and `make`, on macOS run `xcode-select --install`. FMI 2.0 model exchange only; `slbuild` and `linmod` refuse diagrams with a Modelica block. OctaLink's [Modelica page](https://github.com/Foadsf/octalink/blob/main/docs/MODELICA.md) has the details and limits.
- **LibreSolvE (EES) Equation, Thermodynamics & Dimensional Analysis via [LibreSolvE](https://github.com/Foadsf/LibreSolvE)**:
  - Run `python launch_octalab.py --install-libresolve` (or type `libresolve install`, or click **Apps -> LibreSolvE**) to download and SHA-256-verify the pinned monolithic `lse` CLI binary (`v2.1.1`) into `%LOCALAPPDATA%\OctaLab\tools\libresolve\`. An existing executable can be chosen with `--libresolve PATH` or `OCTALAB_LIBRESOLVE`.
  - Open `.lse` / `.ees` files in the **Editor** (EES syntax highlighting, `F5` solves via `solveees`), use the **Current Folder** context menu, or call LibreSolvE directly from Octave scripts and the Command Window:
    ```matlab
    out = solveees('SteamTurbineStage.lse', 'Parameters', struct('P_in', 9000));
    p   = eesprop('Water', 'T', 500, 'P', 8000);          % 70+ pure-managed fluids
    r   = buckinghampi('F_D[N], rho[kg/m^3], V[m/s], D[m], mu[Pa-s]', 'rho, V, D');
    simout = sim('libresolve_steam_turbine');             % OctaLink LibreSolvE Model block
    ```
- **Seamless Embedded Simulink (OctaLink) + CLI Bridge**:
  - Open embedded OctaLink from the **Simulink** button or by typing `simulink` or `open_system('mwe_dc_motor')` in the Command Window.
  - Run block diagrams programmatically from Octave scripts and the Command Window:
    ```matlab
    out = sim('mwe_dc_motor', 'StopTime', '3', 'Backend', 'python');
    plot(out.tout, out.yout); grid on;
    ```
  - Read/write model & block parameters via `get_param()` and `set_param()`.
  - One-click **Push Workspace → Simulink** and **Pull Scope Signals → Octave (`out`)** sync bar.

---

## Monolithic Portable Releases (Download & Run — Zero Archives, Zero Installers)

Tagging `v<version>` triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds and verifies six hardware/vendor-agnostic, single-file monolithic portable executables (plus `SHA256SUMS.txt`) — **no `.zip`, `.tar.gz`, `.7z`, `.dmg`, or helper/runner scripts**:

| Platform & Arch | Single-File Executable | Bundled Inside |
|---|---|---|
| Windows x86_64 | `OctaLab-<ver>-windows-x86_64.exe` | Static MSVC `/MT` + zstd SFX carrying GNU Octave + Python 3.12 + PyQt6 + OctaLab + OctaLink + `octc-windows-x64.exe` |
| Windows arm64 | `OctaLab-<ver>-windows-arm64.exe` | Native ARM64 static MSVC `/MT` + zstd SFX carrying GNU Octave + Python + PyQt6 + OctaLab + OctaLink + native `octc-windows-arm64.exe` |
| Linux x86_64 | `OctaLab-<ver>-linux-x86_64.AppImage` | Single zstd AppImage carrying relocatable GNU Octave + Python 3.12 + PyQt6 + OctaLab + OctaLink + static `octc-linux-x64` (auto Mesa software GL fallback) |
| Linux aarch64 | `OctaLab-<ver>-linux-aarch64.AppImage` | Native ARM64 single zstd AppImage carrying relocatable GNU Octave + Python 3.12 + PyQt6 + OctaLab + OctaLink + static `octc-linux-arm64` |
| macOS Apple Silicon | `OctaLab-<ver>-macos-arm64` | Single ad-hoc signed Mach-O (`__DATA,__octalab_sfx`) carrying relocatable GNU Octave + Python 3.12 + PyQt6 + OctaLab + OctaLink + native `octc-macos-arm64` |
| macOS Intel | `OctaLab-<ver>-macos-x86_64` | Single ad-hoc signed Mach-O (`__DATA,__octalab_sfx`) carrying relocatable GNU Octave + Python 3.12 + PyQt6 + OctaLab + OctaLink + native `octc-macos-x64` |

The Windows and Linux executables are built on their own platform and must pass a test on a clean native runner before publishing. The macOS executables are cross-built on Linux with the method of [floss-macos-gui-mwe](https://github.com/Foadsf/floss-macos-gui-mwe), because GitHub often has no Mac runner to give. [`packaging/macos/check_dist.py`](packaging/macos/check_dist.py) checks architecture, signatures, libraries and contents there. The workflow also runs them on real Macs, but publishing does not wait for that, so the release notes say which file was run on a Mac.

**JModelica is fetched on demand, not bundled.** Its licence (GPL-3.0) would allow bundling. The reasons are size and use: it adds a download of 56 MB (macOS) to 193 MB (Windows) to executables of 511 to 698 MB, and on Windows 618 MB to what the first start unpacks, for everyone, while only Modelica users need it. On Linux and macOS a bundled copy would still not work on its own, because compiling a model needs the system's C compiler. Every platform installs it with one command, `OctaLab-<ver>-... --install-jmodelica`, and the release workflow runs exactly that with each executable and then compiles and simulates a model in both engines.

## Quick Start (From Source)

```bash
git clone --recursive https://github.com/Foadsf/octalab
python -m pip install -e .
python launch_octalab.py
```

On Windows, double-click `launch_octalab.bat` or run `./launch_octalab.ps1`. On Linux/macOS, run `sh launch_octalab.sh`.

### CLI Options

```bash
python launch_octalab.py --list                  # list discovered GNU Octave installs & OctaLink status
python launch_octalab.py --octave /path/to/oct   # target a specific GNU Octave binary
python launch_octalab.py --model mwe_dc_motor    # open directly into an OctaLink Simulink model
python launch_octalab.py --theme dark            # launch with MATLAB R2025a-style Dark theme
python launch_octalab.py --eval "disp(magic(3))" # headless execution in the isolated Octave kernel
python launch_octalab.py --install-jmodelica    # install the JModelica compiler for Modelica models
python launch_octalab.py --install-libresolve   # install the LibreSolvE CLI (lse) for EES models & thermo properties
python launch_octalab.py --reset-profile         # wipe and recreate the private OctaLab profile
python launch_octalab.py --smoke-test smoke_out  # run full end-to-end self-test & capture screenshots
```

## Verification

```bash
pytest -v
python launch_octalab.py --smoke-test smoke_out
```

## License

GNU General Public License v3.0 or later (`GPL-3.0-or-later`), matching GNU Octave and OctaLink.
