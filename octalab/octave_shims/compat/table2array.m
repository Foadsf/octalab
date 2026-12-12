% SPDX-License-Identifier: GPL-3.0-or-later
function A = table2array (T)
  % TABLE2ARRAY  Convert an OctaLab/MATLAB struct-backed table to a numeric matrix.
  if (~isstruct (T) || ~isfield (T, 'Properties'))
    error ('table2array: expected a table.');
  endif
  names = T.Properties.VariableNames;
  cols = cell (1, numel (names));
  for j = 1:numel (names)
    cols{j} = T.(names{j})(:);
  endfor
  A = horzcat (cols{:});
endfunction
