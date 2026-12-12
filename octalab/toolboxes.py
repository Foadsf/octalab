# SPDX-License-Identifier: GPL-3.0-or-later
"""MATLAB Toolbox <-> GNU Octave Forge package catalog & mapping.

Gives MATLAB users familiar Toolbox names while managing real Octave Forge
packages (`pkg list`, `pkg load`, `pkg unload`, `pkg install -forge`).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolboxMapping:
    matlab_name: str
    octave_pkg: str
    category: str
    description: str
    key_functions: tuple[str, ...]


TOOLBOX_CATALOG: tuple[ToolboxMapping, ...] = (
    ToolboxMapping(
        "Control System Toolbox",
        "control",
        "Control & Systems",
        "LTI models (tf, ss, zpk), Bode, Nyquist, Nichols, root locus, LQR, Kalman, pole placement.",
        ("tf", "ss", "zpk", "bode", "nyquist", "step", "impulse", "rlocus", "lqr", "place", "margin", "feedback"),
    ),
    ToolboxMapping(
        "Signal Processing Toolbox",
        "signal",
        "Signal & DSP",
        "Digital & analog filter design (Butterworth, Chebyshev, FIR), spectral estimation, spectrograms.",
        ("butter", "cheby1", "fir1", "filtfilt", "pwelch", "specgram", "findpeaks", "resample", "hilbert", "xcorr"),
    ),
    ToolboxMapping(
        "Statistics and Machine Learning Toolbox",
        "statistics",
        "Math & Statistics",
        "Probability distributions, hypothesis testing, ANOVA, regression, PCA, k-means, SVM, KNN.",
        ("normpdf", "normcdf", "ttest2", "anova1", "regress", "pca", "kmeans", "fitcsvm", "fitcknn", "boxplot"),
    ),
    ToolboxMapping(
        "Optimization Toolbox",
        "optim",
        "Math & Optimization",
        "Nonlinear least squares, constrained/unconstrained optimization, curve fitting, linear programming.",
        ("lsqcurvefit", "lsqnonlin", "fmincon", "nonlin_min", "leasqr", "linprog", "quadprog"),
    ),
    ToolboxMapping(
        "Symbolic Math Toolbox",
        "symbolic",
        "Math & Symbolic",
        "Exact symbolic differentiation, integration, Laplace/Fourier transforms, ODE solving via SymPy.",
        ("syms", "sym", "diff", "int", "laplace", "ilaplace", "solve", "dsolve", "simplify", "taylor", "latex"),
    ),
    ToolboxMapping(
        "Image Processing Toolbox",
        "image",
        "Image & Vision",
        "Image filtering, morphology, edge detection, segmentation, geometric transforms, color spaces.",
        ("imread", "imshow", "imfilter", "edge", "imresize", "imrotate", "bwlabel", "regionprops", "medfilt2"),
    ),
    ToolboxMapping(
        "Curve Fitting & Spline Toolbox",
        "splines",
        "Math & Fitting",
        "Cubic, smoothing, B-splines, piecewise polynomials, interpolation, and differentiation.",
        ("csaps", "csapi", "spaps", "fnval", "fnder", "ppval", "spline"),
    ),
    ToolboxMapping(
        "Communications Toolbox",
        "communications",
        "Signal & Comms",
        "Modulation (QAM, PSK, FSK), channel coding, AWGN, BER analysis, Galois fields.",
        ("awgn", "qammod", "qamdemod", "pskmod", "biterr", "eyediagram", "scatterplot"),
    ),
    ToolboxMapping(
        "Global Optimization Toolbox",
        "ga",
        "Math & Optimization",
        "Genetic algorithms for derivative-free global optimization.",
        ("ga", "gaoptimset"),
    ),
    ToolboxMapping(
        "Fuzzy Logic Toolbox",
        "fuzzy-logic-toolkit",
        "Control & AI",
        "Mamdani and Sugeno fuzzy inference systems, membership functions, defuzzification.",
        ("newfis", "addvar", "addmf", "addrule", "evalfis", "plotmf"),
    ),
    ToolboxMapping(
        "Financial Toolbox",
        "financial",
        "Finance",
        "Cash flows, IRR, NPV, portfolio optimization, moving averages, technical indicators.",
        ("irr", "pvvar", "fvvar", "effrr", "bolling", "movavg", "rsindex"),
    ),
    ToolboxMapping(
        "Parallel Computing Toolbox",
        "parallel",
        "Performance",
        "Multi-core parallel array/cell evaluation (`pararrayfun`, `parcellfun`) and cluster execution.",
        ("pararrayfun", "parcellfun", "nproc"),
    ),
    ToolboxMapping(
        "Mapping Toolbox",
        "mapping",
        "Geospatial",
        "Geographic projections, geodetic distances, shapefiles, coordinate conversions.",
        ("distance", "azimuth", "deg2km", "km2deg", "shaperead", "geoshow"),
    ),
    ToolboxMapping(
        "Data Import & Tables (Tablicious)",
        "tablicious",
        "Data & I/O",
        "MATLAB-compatible `table`, `datetime`, `duration`, `categorical`, and `string` arrays.",
        ("table", "datetime", "duration", "categorical", "string", "readtable", "writetable"),
    ),
    ToolboxMapping(
        "Spreadsheet & Data I/O",
        "io",
        "Data & I/O",
        "Excel (.xlsx/.xls), ODS, CSV, XML, and structured file import/export.",
        ("xlsread", "xlswrite", "csv2cell", "cell2csv", "odswrite"),
    ),
    ToolboxMapping(
        "Audio Toolbox",
        "audio",
        "Audio & Video",
        "Audio I/O, MIDI, pitch/spectral analysis, and sound playback.",
        ("audioread", "audiowrite", "audioinfo", "soundsc"),
    ),
    ToolboxMapping(
        "Instrument Control Toolbox",
        "instrument-control",
        "Hardware",
        "Serial, TCP, UDP, SPI, I2C, MODBUS, and VISA hardware instrumentation.",
        ("serialport", "tcpclient", "udpport", "i2c", "spi"),
    ),
    ToolboxMapping(
        "Aerospace & Attitude (Quaternion)",
        "quaternion",
        "Robotics & Aerospace",
        "Quaternion algebra, rotations, SLERP, and 3D attitude transformations.",
        ("quaternion", "rot2q", "q2rot", "slerp"),
    ),
    ToolboxMapping(
        "Computational Geometry (MatGeom)",
        "matgeom",
        "Geometry & CAD",
        "2D/3D polygons, meshes, transforms, intersections, and geometric primitives.",
        ("drawPolygon", "drawMesh", "createRotation", "intersectLines"),
    ),
)

OCTAVE_TO_MATLAB: dict[str, ToolboxMapping] = {t.octave_pkg: t for t in TOOLBOX_CATALOG}
MATLAB_TO_OCTAVE: dict[str, ToolboxMapping] = {t.matlab_name.lower(): t for t in TOOLBOX_CATALOG}


def lookup_matlab_name(octave_pkg: str) -> str:
    m = OCTAVE_TO_MATLAB.get(octave_pkg.lower())
    return m.matlab_name if m else f"{octave_pkg} (Octave Forge)"
