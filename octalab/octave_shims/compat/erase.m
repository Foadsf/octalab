% SPDX-License-Identifier: GPL-3.0-or-later
function out = erase (str, pat)
  % ERASE  Remove all occurrences of pat from str.
  out = strrep (str, pat, '');
endfunction
