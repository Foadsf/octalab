% SPDX-License-Identifier: GPL-3.0-or-later
function Y = rescale (X, a, b)
  % RESCALE  Scale entries of array X to interval [a, b] (default [0, 1]).
  if (nargin < 2); a = 0; endif
  if (nargin < 3); b = 1; endif
  lo = min (X(:));
  hi = max (X(:));
  if (hi == lo)
    Y = repmat (a, size (X));
  else
    Y = a + (X - lo) .* ((b - a) / (hi - lo));
  endif
endfunction
