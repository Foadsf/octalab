% SPDX-License-Identifier: GPL-3.0-or-later
function T = array2table (A, varargin)
  % ARRAY2TABLE  MATLAB-compatible lightweight struct-backed table from 2-D numeric array.
  [nr, nc] = size (A);
  names = cell (1, nc);
  for j = 1:nc
    names{j} = sprintf ('Var%d', j);
  endfor
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (char (varargin{k}), 'VariableNames'))
      names = cellstr (varargin{k + 1});
    endif
  endfor
  T = struct ();
  for j = 1:nc
    T.(names{j}) = A(:, j);
  endfor
  T.Properties = struct ('VariableNames', {names}, 'RowCount', nr, 'IsOctaLabTable', true);
endfunction
