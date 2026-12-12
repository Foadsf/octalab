% SPDX-License-Identifier: GPL-3.0-or-later
function close_system (sys, varargin)
  % CLOSE_SYSTEM  Close a loaded Simulink/OctaLink model.
  if (nargin >= 2 && isnumeric (varargin{1}) && varargin{1} == 1)
    save_system (char (sys));
  endif
  if (nargin >= 1 && strcmp (getenv ('OCTALAB_GCS'), char (sys)))
    setenv ('OCTALAB_GCS', '');
  elseif (nargin == 0)
    setenv ('OCTALAB_GCS', '');
  endif
endfunction
