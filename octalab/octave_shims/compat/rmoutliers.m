% SPDX-License-Identifier: GPL-3.0-or-later
function [y, tf] = rmoutliers (x, varargin)
  % RMOUTLIERS  Remove outlier elements or rows.
  if (isvector (x))
    tf = isoutlier (x, varargin{:});
    y = x(~tf);
  else
    tf = any (isoutlier (x, varargin{:}), 2);
    y = x(~tf, :);
  endif
endfunction
