% SPDX-License-Identifier: GPL-3.0-or-later
function out = extractBefore (str, pat)
  % EXTRACTBEFORE  Extract substring before first occurrence of pat.
  if (iscell (str))
    out = cellfun (@(s) extractBefore (s, pat), str, 'UniformOutput', false);
    return;
  endif
  idx = strfind (str, pat);
  if (isempty (idx))
    out = '';
  else
    out = str(1:idx(1) - 1);
  endif
endfunction
