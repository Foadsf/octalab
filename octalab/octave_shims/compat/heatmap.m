% SPDX-License-Identifier: GPL-3.0-or-later
function h = heatmap (data, varargin)
  % HEATMAP  MATLAB-compatible 2-D heatmap visualization using imagesc + colorbar.
  h = imagesc (data);
  colorbar ();
  colormap ('parula');
endfunction
