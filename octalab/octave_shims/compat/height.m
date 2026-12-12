% SPDX-License-Identifier: GPL-3.0-or-later
function n = height (x)
  % HEIGHT  Number of rows in a table or matrix.
  if (isstruct (x) && isfield (x, 'Properties') && isfield (x.Properties, 'RowCount'))
    n = x.Properties.RowCount;
  else
    n = size (x, 1);
  endif
endfunction
