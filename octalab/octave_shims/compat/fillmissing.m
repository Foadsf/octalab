% SPDX-License-Identifier: GPL-3.0-or-later
function y = fillmissing (x, method, varargin)
  % FILLMISSING  Fill NaN entries ('linear', 'previous', 'next', 'nearest', 'constant').
  if (nargin < 2); method = 'linear'; endif
  is_row = isrow (x);
  if (is_row); x = x(:); endif
  y = x;
  [n, m] = size (x);
  idx = (1:n)';
  for j = 1:m
    col = x(:, j);
    miss = isnan (col);
    if (~any (miss) || all (miss)); continue; endif
    if (strcmpi (method, 'constant'))
      cval = 0;
      if (~isempty (varargin)); cval = varargin{1}; endif
      col(miss) = cval;
    else
      ok = ~miss;
      if (strcmpi (method, 'previous'))
        col(miss) = interp1 (idx(ok), col(ok), idx(miss), 'previous', 'extrap');
      elseif (strcmpi (method, 'next'))
        col(miss) = interp1 (idx(ok), col(ok), idx(miss), 'next', 'extrap');
      elseif (strcmpi (method, 'nearest'))
        col(miss) = interp1 (idx(ok), col(ok), idx(miss), 'nearest', 'extrap');
      else
        col(miss) = interp1 (idx(ok), col(ok), idx(miss), 'linear', 'extrap');
      endif
    endif
    y(:, j) = col;
  endfor
  if (is_row); y = y.'; endif
endfunction
