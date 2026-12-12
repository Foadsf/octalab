% SPDX-License-Identifier: GPL-3.0-or-later
function t = tiledlayout (varargin)
  % TILEDLAYOUT  MATLAB-compatible tiled subplot layout shim for GNU Octave.
  global __octalab_tl_rows __octalab_tl_cols __octalab_tl_idx __octalab_tl_fig;
  if (nargin >= 2 && isnumeric (varargin{1}) && isnumeric (varargin{2}))
    __octalab_tl_rows = varargin{1};
    __octalab_tl_cols = varargin{2};
  else
    __octalab_tl_rows = 1;
    __octalab_tl_cols = 1;
  endif
  __octalab_tl_idx = 0;
  __octalab_tl_fig = gcf ();
  clf (__octalab_tl_fig);
  t = struct ('GridSize', [__octalab_tl_rows, __octalab_tl_cols], 'Figure', __octalab_tl_fig);
endfunction
