% SPDX-License-Identifier: GPL-3.0-or-later
function n = strlength (s)
  % STRLENGTH  MATLAB-compatible string length for char arrays or cellstr.
  if (iscell (s))
    n = cellfun (@length, s);
  else
    n = length (s);
  endif
endfunction
