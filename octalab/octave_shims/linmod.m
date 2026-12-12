% SPDX-License-Identifier: GPL-3.0-or-later
function [A, B, C, D] = linmod (sys, varargin)
  % LINMOD  Extract linearized state-space [A, B, C, D] from an OctaLink/Simulink model.
  %   [A, B, C, D] = linmod ('mwe_dc_motor')
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('linmod: requires OctaLab Simulink bridge.');
  endif
  res_file = [tempname() '_octalab_linmod.json'];
  cmd = sprintf ('"%s" "%s" linmod "%s" "%s"', py_exe, runner, char (sys), res_file);
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('linmod: %s', strtrim (output));
    endif
    data = jsondecode (fileread (res_file));
    if (~data.ok)
      error ('linmod: %s', data.error);
    endif
    A = data.A;
    B = data.B;
    C = data.C;
    D = data.D;
  unwind_protect_cleanup
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
