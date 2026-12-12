% SPDX-License-Identifier: GPL-3.0-or-later
function T = readtable (filename, varargin)
  % READTABLE  Read a delimited CSV/TSV file with optional header row into a table struct.
  fid = fopen (filename, 'r');
  if (fid < 0); error ('readtable: cannot open %s', filename); endif
  first = fgetl (fid);
  fclose (fid);
  delim = ',';
  if (isempty (strfind (first, ',')) && ~isempty (strfind (first, sprintf ('\t'))))
    delim = sprintf ('\t');
  endif
  raw_hdr = strsplit (strtrim (first), delim);
  has_header = any (cellfun (@(s) isnan (str2double (strtrim (s))), raw_hdr));
  if (has_header)
    data = dlmread (filename, delim, 1, 0);
    names = cellfun (@(s) regexprep (strtrim (s), '[^A-Za-z0-9_]', '_'), raw_hdr, 'UniformOutput', false);
    for j = 1:numel (names)
      if (isempty (names{j}) || isdigit (names{j}(1)))
        names{j} = sprintf ('Var%d', j);
      endif
    endfor
  else
    data = dlmread (filename, delim, 0, 0);
    names = arrayfun (@(j) sprintf ('Var%d', j), 1:size (data, 2), 'UniformOutput', false);
  endif
  T = array2table (data, 'VariableNames', names(1:size (data, 2)));
endfunction
