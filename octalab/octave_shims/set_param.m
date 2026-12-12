% SPDX-License-Identifier: GPL-3.0-or-later
function set_param (target, varargin)
  % SET_PARAM  Modify parameter(s) on an OctaLink Simulink model or block.
  %   set_param ('mwe_dc_motor', 'StopTime', '10')
  if (mod (numel (varargin), 2) ~= 0 || isempty (varargin))
    error ('set_param: expected Name, Value pairs.');
  endif
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('set_param: requires OctaLab Simulink bridge.');
  endif
  for k = 1:2:numel (varargin)
    pname = char (varargin{k});
    pval = varargin{k + 1};
    if (isnumeric (pval))
      pval = num2str (pval);
    endif
    cmd = sprintf ('"%s" "%s" set_param "%s" "%s" "%s"', py_exe, runner, target, pname, char (pval));
    [status, output] = system (cmd);
    if (status ~= 0)
      error ('set_param: %s', strtrim (output));
    endif
  endfor
endfunction
