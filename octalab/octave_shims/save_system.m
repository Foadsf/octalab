% SPDX-License-Identifier: GPL-3.0-or-later
function save_system (sys, varargin)
  % SAVE_SYSTEM  Save an OctaLink/Simulink model to disk.
  if (nargin < 1 || isempty (sys))
    sys = gcs ();
  endif
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('save_system: requires OctaLab Simulink bridge.');
  endif
  if (numel (varargin) >= 1 && ischar (varargin{1}))
    cmd = sprintf ('"%s" "%s" save_system "%s" "%s"', py_exe, runner, char (sys), char (varargin{1}));
  else
    cmd = sprintf ('"%s" "%s" save_system "%s"', py_exe, runner, char (sys));
  endif
  [status, output] = system (cmd);
  if (status ~= 0)
    error ('save_system: %s', strtrim (output));
  endif
endfunction
