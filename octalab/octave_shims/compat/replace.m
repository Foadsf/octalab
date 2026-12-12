% SPDX-License-Identifier: GPL-3.0-or-later
function out = replace (str, old, new)
  % REPLACE  MATLAB-compatible string replacement wrapper.
  out = strrep (str, old, new);
endfunction
