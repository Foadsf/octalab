% SPDX-License-Identifier: GPL-3.0-or-later
function M = readmatrix (filename, varargin)
  % READMATRIX  Read numeric matrix from CSV/TSV/whitespace delimited text file.
  M = dlmread (filename);
endfunction
