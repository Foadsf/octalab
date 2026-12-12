% SPDX-License-Identifier: GPL-3.0-or-later
function y = movstd (x, k, varargin)
  % MOVSTD  MATLAB-compatible moving standard deviation.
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
      if (numel (seg) <= 1)
        y(i, j) = 0;
      else
        y(i, j) = std (seg);
      endif
    endfor
  endfor
  if (is_row); y = y.'; endif
endfunction
