% SPDX-License-Identifier: GPL-3.0-or-later
function h = load_system (name)
  % LOAD_SYSTEM  Load a Simulink/OctaLink model headlessly and set it as current system.
  if (nargin < 1 || isempty (name))
    error ('load_system: model name required.');
  endif
  get_param (char (name), 'StopTime');
  [~, stem] = fileparts (char (name));
  setenv ('OCTALAB_GCS', stem);
  h = stem;
endfunction
