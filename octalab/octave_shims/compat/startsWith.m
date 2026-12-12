% SPDX-License-Identifier: GPL-3.0-or-later
function tf = startsWith (str, pat, varargin)
  % STARTSWITH  Determine if strings start with pattern.
  ignore_case = false;
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (varargin{k}, 'IgnoreCase'))
      ignore_case = logical (varargin{k + 1});
    endif
  endfor
  scalar_in = ischar (str);
  s = cellstr (str);
  pats = cellstr (pat);
  tf = false (size (s));
  for i = 1:numel (s)
    for j = 1:numel (pats)
      n = numel (pats{j});
      if (ignore_case)
        hit = strncmpi (s{i}, pats{j}, n);
      else
        hit = strncmp (s{i}, pats{j}, n);
      endif
      if (hit); tf(i) = true; break; endif
    endfor
  endfor
  if (scalar_in); tf = tf(1); endif
endfunction
