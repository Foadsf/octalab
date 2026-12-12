% SPDX-License-Identifier: GPL-3.0-or-later
function val = get_param (target, param_name)
  % GET_PARAM  Inspect a parameter on an OctaLink Simulink model or block.
  %   get_param ('mwe_dc_motor', 'StopTime')
  %   get_param ('mwe_dc_motor/Gain', 'Gain')
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('get_param: requires OctaLab Simulink bridge.');
  endif
  res_file = [tempname() '_octalab_gp.json'];
  cmd = sprintf ('"%s" "%s" get_param "%s" "%s" "%s"', py_exe, runner, target, param_name, res_file);
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('get_param: %s', strtrim (output));
    endif
    data = jsondecode (fileread (res_file));
    if (~data.ok)
      error ('get_param: %s', data.error);
    endif
    val = data.value;
  unwind_protect_cleanup
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
