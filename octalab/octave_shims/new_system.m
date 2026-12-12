% SPDX-License-Identifier: GPL-3.0-or-later
function h = new_system (name, varargin)
  % NEW_SYSTEM  Create a new blank OctaLink/Simulink model.
  %   new_system ('myModel')
  if (nargin < 1 || isempty (name))
    name = 'untitled';
  endif
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('new_system: requires OctaLab Simulink bridge.');
  endif
  res_file = [tempname() '_octalab_ns.json'];
  cmd = sprintf ('"%s" "%s" new_system "%s" "%s"', py_exe, runner, char (name), res_file);
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('new_system: %s', strtrim (output));
    endif
    data = jsondecode (fileread (res_file));
    setenv ('OCTALAB_GCS', data.name);
    h = data.name;
  unwind_protect_cleanup
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
