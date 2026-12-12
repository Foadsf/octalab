% SPDX-License-Identifier: GPL-3.0-or-later
function openvar (varname)
  % Open a workspace variable in OctaLab's MATLAB-style Variable Editor.
  if (nargin < 1 || ~ischar (varname))
    error ('openvar: expected variable name string.');
  endif
  if (strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
    octalab_emit_event ('openvar', struct ('name', varname));
  else
    evalin ('caller', varname);
  endif
endfunction
