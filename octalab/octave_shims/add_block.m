% SPDX-License-Identifier: GPL-3.0-or-later
function blk = add_block (src, dest, varargin)
  % ADD_BLOCK  Add a block from the Simulink library to an OctaLink model.
  %   add_block ('simulink/Sources/Step', 'myModel/Step1', 'step_time', '0.5')
  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('add_block: requires OctaLab Simulink bridge.');
  endif
  if (mod (numel (varargin), 2) ~= 0)
    error ('add_block: expected Name, Value pairs.');
  endif
  pstruct = struct ();
  for k = 1:2:numel (varargin)
    pname = char (varargin{k});
    pval = varargin{k + 1};
    if (isnumeric (pval))
      pval = num2str (pval);
    endif
    pstruct.(pname) = char (pval);
  endfor
  pjson = strrep (jsonencode (pstruct), '"', '\"');
  if (isempty (varargin))
    cmd = sprintf ('"%s" "%s" add_block "%s" "%s"', py_exe, runner, char (src), char (dest));
  else
    cmd = sprintf ('"%s" "%s" add_block "%s" "%s" "%s"', py_exe, runner, char (src), char (dest), pjson);
  endif
  [status, output] = system (cmd);
  if (status ~= 0)
    error ('add_block: %s', strtrim (output));
  endif
  blk = char (dest);
endfunction
