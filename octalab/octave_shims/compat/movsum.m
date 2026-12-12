% SPDX-License-Identifier: GPL-3.0-or-later
function y = movsum (x, k, varargin)
  % MOVSUM  MATLAB-compatible moving sum.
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
    seg = x(max (1, i - kb):min (n, i + kf), :);
    seg(isnan (seg)) = 0;
    y(i, :) = sum (seg, 1);
  endfor
  if (is_row); y = y.'; endif
endfunction
