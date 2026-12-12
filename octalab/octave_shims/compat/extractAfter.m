% SPDX-License-Identifier: GPL-3.0-or-later
function out = extractAfter (str, pat)
  % EXTRACTAFTER  Extract substring after first occurrence of pat.
  if (iscell (str))
    out = cellfun (@(s) extractAfter (s, pat), str, 'UniformOutput', false);
    return;
  endif
  idx = strfind (str, pat);
  if (isempty (idx))
    out = '';
  else
    out = str(idx(1) + length (pat):end);
  endif
endfunction
