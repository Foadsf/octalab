% SPDX-License-Identifier: GPL-3.0-or-later
function paths = find_system (sys, varargin)
  % FIND_SYSTEM  List blocks in an OctaLink/Simulink model.
  %   find_system ('mwe_dc_motor')
  %   find_system ('mwe_dc_motor', 'BlockType', 'Gain')
  if (nargin < 1 || isempty (sys))
    sys = gcs ();
  endif
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('find_system: requires OctaLab Simulink bridge.');
  endif
  btype = '';
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (char (varargin{k}), 'BlockType'))
      btype = char (varargin{k + 1});
    endif
  endfor
  res_file = [tempname() '_octalab_fs.json'];
  if (isempty (btype))
    cmd = sprintf ('"%s" "%s" find_system "%s" "%s"', py_exe, runner, char (sys), res_file);
  else
    cmd = sprintf ('"%s" "%s" find_system "%s" "%s" "%s"', py_exe, runner, char (sys), res_file, btype);
  endif
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('find_system: %s', strtrim (output));
    endif
    data = jsondecode (fileread (res_file));
    if (~data.ok)
      error ('find_system: %s', data.error);
    endif
    if (iscell (data.paths))
      paths = data.paths;
    else
      paths = cellstr (data.paths);
    endif
  unwind_protect_cleanup
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
