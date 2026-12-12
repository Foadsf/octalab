% SPDX-License-Identifier: GPL-3.0-or-later
function delete_line (sys, src_port, dst_port)
  % DELETE_LINE  Disconnect two block ports in an OctaLink/Simulink model.
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('delete_line: requires OctaLab Simulink bridge.');
  endif
  cmd = sprintf ('"%s" "%s" delete_line "%s" "%s" "%s"', py_exe, runner, char (sys), char (src_port), char (dst_port));
  [status, output] = system (cmd);
  if (status ~= 0)
    error ('delete_line: %s', strtrim (output));
  endif
endfunction
