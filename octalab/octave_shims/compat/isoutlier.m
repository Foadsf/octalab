% SPDX-License-Identifier: GPL-3.0-or-later
function tf = isoutlier (x, method)
  % ISOUTLIER  Detect outliers using MATLAB default MAD ('median') or 'mean' (3-sigma).
  if (nargin < 2); method = 'median'; endif
  is_row = isrow (x);
  if (is_row); x = x(:); endif
  [n, m] = size (x);
  tf = false (n, m);
  for j = 1:m
    col = x(:, j);
    ok = ~isnan (col);
    v = col(ok);
    if (numel (v) < 3); continue; endif
    if (strcmpi (method, 'mean'))
      c = mean (v); s = std (v);
      tf(:, j) = abs (col - c) > 3 * s;
    else
      med = median (v);
      mad_val = 1.4826 * median (abs (v - med));
      if (mad_val > 0)
        tf(:, j) = abs (col - med) > 3 * mad_val;
      endif
    endif
  endfor
  if (is_row); tf = tf.'; endif
endfunction
