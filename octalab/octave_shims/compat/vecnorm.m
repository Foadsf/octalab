% SPDX-License-Identifier: GPL-3.0-or-later
function n = vecnorm (A, p, dim)
  % VECNORM  MATLAB-compatible vector-wise p-norm along dimension dim.
  if (nargin < 2 || isempty (p)); p = 2; endif
  if (nargin < 3)
    sz = size (A);
    dim = find (sz ~= 1, 1);
    if (isempty (dim)); dim = 1; endif
  endif
  if (isinf (p))
    n = max (abs (A), [], dim);
  elseif (p == 2)
    n = sqrt (sum (abs (A).^2, dim));
  elseif (p == 1)
    n = sum (abs (A), dim);
  else
    n = sum (abs (A).^p, dim).^(1 / p);
  endif
endfunction
