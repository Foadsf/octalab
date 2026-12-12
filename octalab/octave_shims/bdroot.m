% SPDX-License-Identifier: GPL-3.0-or-later
function name = bdroot (sys)
  % BDROOT  Return the root block diagram name.
  if (nargin < 1 || isempty (sys))
    name = gcs ();
  else
    parts = strsplit (char (sys), '/');
    name = parts{1};
  endif
endfunction
