% SPDX-License-Identifier: GPL-3.0-or-later
function delete_block (target)
  % DELETE_BLOCK  Remove a block and its attached wires from an OctaLink model.
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('delete_block: requires OctaLab Simulink bridge.');
  endif
  cmd = sprintf ('"%s" "%s" delete_block "%s"', py_exe, runner, char (target));
  [status, output] = system (cmd);
  if (status ~= 0)
    error ('delete_block: %s', strtrim (output));
  endif
endfunction
