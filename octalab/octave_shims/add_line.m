% SPDX-License-Identifier: GPL-3.0-or-later
function add_line (sys, src_port, dst_port, varargin)
  % ADD_LINE  Connect two block ports in an OctaLink/Simulink model.
  %   add_line ('myModel', 'Step1/1', 'Gain1/1')
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('add_line: requires OctaLab Simulink bridge.');
  endif
  lbl = '';
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (char (varargin{k}), 'Name'))
      lbl = char (varargin{k + 1});
    endif
  endfor
  if (isempty (lbl))
    cmd = sprintf ('"%s" "%s" add_line "%s" "%s" "%s"', py_exe, runner, char (sys), char (src_port), char (dst_port));
  else
    cmd = sprintf ('"%s" "%s" add_line "%s" "%s" "%s" "%s"', py_exe, runner, char (sys), char (src_port), char (dst_port), lbl);
  endif
  [status, output] = system (cmd);
  if (status ~= 0)
    error ('add_line: %s', strtrim (output));
  endif
endfunction
