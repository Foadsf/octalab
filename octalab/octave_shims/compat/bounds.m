% SPDX-License-Identifier: GPL-3.0-or-later
function [S, L] = bounds (A, varargin)
  % BOUNDS  Simultaneously return minimum and maximum elements (MATLAB R2017b+).
  S = min (A, [], varargin{:});
  L = max (A, [], varargin{:});
endfunction
