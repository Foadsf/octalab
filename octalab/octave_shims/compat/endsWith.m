% SPDX-License-Identifier: GPL-3.0-or-later
function tf = endsWith (str, pat, varargin)
  % ENDSWITH  Determine if strings end with pattern.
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
    hay = s{i};
    for j = 1:numel (pats)
      ndl = pats{j};
      n = numel (ndl);
      if (numel (hay) >= n)
        tail_s = hay(end-n+1:end);
        hit = (ignore_case && strcmpi (tail_s, ndl)) || (~ignore_case && strcmp (tail_s, ndl));
        if (hit); tf(i) = true; break; endif
      endif
    endfor
  endfor
  if (scalar_in); tf = tf(1); endif
endfunction
