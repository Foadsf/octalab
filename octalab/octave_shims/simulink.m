% SPDX-License-Identifier: GPL-3.0-or-later
function simulink (varargin)
  % Open the embedded OctaLink (Simulink-style) Start Page and Block Editor inside OctaLab.
  payload = struct ('action', 'open_simulink');
  if (nargin >= 1 && ischar (varargin{1}))
    payload.model = varargin{1};
  endif
  if (strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
    octalab_emit_event ('simulink', payload);
  else
    fprintf ('OctaLab Simulink bridge requires running inside OctaLab.\n');
  endif
endfunction
