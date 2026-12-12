% SPDX-License-Identifier: GPL-3.0-or-later
function y = movmean (x, k, varargin)
  % MOVMEAN  MATLAB-compatible moving mean over sliding window k (scalar or [kb kf]).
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
    seg = x(lo:hi, :);
    valid = ~isnan (seg);
    cnt = sum (valid, 1);
    seg(~valid) = 0;
    y(i, :) = sum (seg, 1) ./ max (cnt, 1);
    y(i, cnt == 0) = NaN;
  endfor
  if (is_row); y = y.'; endif
endfunction
