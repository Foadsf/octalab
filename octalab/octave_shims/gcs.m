% SPDX-License-Identifier: GPL-3.0-or-later
function name = gcs ()
  % GCS  Return the current OctaLink/Simulink system name.
  name = getenv ('OCTALAB_GCS');
endfunction
