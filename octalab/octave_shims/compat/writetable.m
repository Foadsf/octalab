% SPDX-License-Identifier: GPL-3.0-or-later
function writetable (T, filename)
  % WRITETABLE  Write an OctaLab/MATLAB table struct with header row to CSV.
  if (~isstruct (T) || ~isfield (T, 'Properties'))
    error ('writetable: expected a table.');
  endif
  names = T.Properties.VariableNames;
  A = table2array (T);
  fid = fopen (filename, 'w');
  if (fid < 0); error ('writetable: cannot write %s', filename); endif
  fprintf (fid, '%s\n', strjoin (names, ','));
  for i = 1:size (A, 1)
    fprintf (fid, '%s\n', strjoin (arrayfun (@(v) sprintf ('%.15g', v), A(i, :), 'UniformOutput', false), ','));
  endfor
  fclose (fid);
endfunction
