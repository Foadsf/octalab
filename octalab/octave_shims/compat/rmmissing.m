% SPDX-License-Identifier: GPL-3.0-or-later
function [y, tf] = rmmissing (x)
  % RMMISSING  Remove rows (or vector elements) containing missing/NaN entries.
  if (isvector (x))
    tf = ismissing (x);
    y = x(~tf);
  else
    tf = any (ismissing (x), 2);
    y = x(~tf, :);
  endif
endfunction
