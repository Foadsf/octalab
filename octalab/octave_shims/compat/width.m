% SPDX-License-Identifier: GPL-3.0-or-later
function n = width (x)
  % WIDTH  Number of variables/columns in a table or matrix.
  if (isstruct (x) && isfield (x, 'Properties') && isfield (x.Properties, 'VariableNames'))
    n = numel (x.Properties.VariableNames);
  else
    n = size (x, 2);
  endif
endfunction
