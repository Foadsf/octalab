% SPDX-License-Identifier: GPL-3.0-or-later
function tf = ismissing (x)
  % ISMISSING  Detect NaN / empty missing entries.
  if (isnumeric (x))
    tf = isnan (x);
  elseif (iscell (x))
    tf = cellfun (@(c) isempty (c) || (isnumeric (c) && all (isnan (c(:)))), x);
  else
    tf = false (size (x));
  endif
endfunction
