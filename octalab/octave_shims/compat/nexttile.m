% SPDX-License-Identifier: GPL-3.0-or-later
function ax = nexttile (varargin)
  % NEXTTILE  Advance to the next tile in a tiledlayout.
  global __octalab_tl_rows __octalab_tl_cols __octalab_tl_idx;
  if (isempty (__octalab_tl_rows) || isempty (__octalab_tl_cols))
    __octalab_tl_rows = 1;
    __octalab_tl_cols = 1;
    __octalab_tl_idx = 0;
  endif
  if (nargin >= 1 && isnumeric (varargin{1}))
    __octalab_tl_idx = varargin{1};
  else
    __octalab_tl_idx = __octalab_tl_idx + 1;
  endif
  ax = subplot (__octalab_tl_rows, __octalab_tl_cols, __octalab_tl_idx);
endfunction
