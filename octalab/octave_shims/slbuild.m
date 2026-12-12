% SPDX-License-Identifier: GPL-3.0-or-later
function info = slbuild (sys, varargin)
  % SLBUILD  Generate standalone ANSI C99 Embedded Coder source (.h/.c) for an OctaLink model.
  %   slbuild ('mwe_dc_motor')
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('slbuild: requires OctaLab Simulink bridge.');
  endif
  out_base = '';
  if (numel (varargin) >= 1 && ischar (varargin{1}))
    out_base = char (varargin{1});
  endif
  res_file = [tempname() '_octalab_slbuild.json'];
  cmd = sprintf ('"%s" "%s" slbuild "%s" "%s" "%s"', py_exe, runner, char (sys), out_base, res_file);
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('slbuild: %s', strtrim (output));
    endif
    data = jsondecode (fileread (res_file));
    if (~data.ok)
      error ('slbuild: %s', data.error);
    endif
    if (nargout == 0)
      fprintf ('### Embedded Coder C99 build complete:\n  Header: %s\n  Source: %s\n', data.header, data.source);
    else
      info = data;
    endif
  unwind_protect_cleanup
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
