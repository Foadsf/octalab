% SPDX-License-Identifier: GPL-3.0-or-later
function open_system (model_name)
  % Open an OctaLink (.json) Simulink model in OctaLab's embedded Simulink tab.
  if (nargin < 1)
    simulink ();
    return;
  endif
  payload = struct ('action', 'open_system', 'model', char (model_name));
  if (strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
    octalab_emit_event ('open_system', payload);
  else
    fprintf ('Opening system: %s\n', char (model_name));
  endif
endfunction
