% SPDX-License-Identifier: GPL-3.0-or-later
function tf = contains (str, pat, varargin)
  % CONTAINS  Determine if pattern is in strings (MATLAB R2016b+ compatible).
  ignore_case = false;
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (varargin{k}, 'IgnoreCase'))
      ignore_case = logical (varargin{k + 1});
    endif
  endfor
  if (ischar (str))
    s = {str};
    scalar_in = true;
  else
    s = str;
    scalar_in = false;
  endif
  if (ischar (pat))
    pats = {pat};
  else
    pats = pat;
  endif
  tf = false (size (s));
  for i = 1:numel (s)
    hay = s{i};
    if (ignore_case); hay = lower (hay); endif
    for j = 1:numel (pats)
      ndl = pats{j};
      if (ignore_case); ndl = lower (ndl); endif
      if (~isempty (strfind (hay, ndl)))
        tf(i) = true;
        break;
      endif
    endfor
  endfor
  if (scalar_in); tf = tf(1); endif
endfunction
