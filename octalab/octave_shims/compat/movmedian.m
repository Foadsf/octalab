% SPDX-License-Identifier: GPL-3.0-or-later
function y = movmedian (x, k, varargin)
  % MOVMEDIAN  MATLAB-compatible moving median.
  if (isscalar (k))
    kb = floor ((k - 1) / 2);
    kf = ceil ((k - 1) / 2);
  else
    kb = k(1); kf = k(2);
  endif
  is_row = isrow (x);
  if (is_row); x = x(:); endif
  [n, m] = size (x);
  y = zeros (n, m);
  for i = 1:n
    lo = max (1, i - kb);
    hi = min (n, i + kf);
    for j = 1:m
      seg = x(lo:hi, j);
      seg = seg(~isnan (seg));
      y(i, j) = isempty (seg) * NaN;
      if (~isempty (seg)); y(i, j) = median (seg); endif
    endfor
  endfor
  if (is_row); y = y.'; endif
endfunction
