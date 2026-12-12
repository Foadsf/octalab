% SPDX-License-Identifier: GPL-3.0-or-later
function octalab_emit_event (kind, payload)
  % Emit a structured out-of-band UI event marker recognized by OctaLab's kernel bridge.
  if (nargin < 2)
    payload = struct ();
  endif
  msg = struct ('kind', kind, 'payload', payload);
  fprintf ('__OCTALAB_EVENT__%s__END_EVENT__\n', jsonencode (msg));
  fflush (stdout);
endfunction
