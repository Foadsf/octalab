% SPDX-License-Identifier: GPL-3.0-or-later
function res = octalab_modelica_invoke (caller, mode, req)
  % Internal helper invoking octalab/modelica_cli.py from simmodelica(), compilemodelica() and jmodelica().
  py_exe = getenv ('OCTALAB_PYTHON');
  cli = getenv ('OCTALAB_MODELICA_CLI');
  if (isempty (py_exe) || isempty (cli))
    error ('%s: OCTALAB_PYTHON / OCTALAB_MODELICA_CLI not configured. Launch via OctaLab.', caller);
  endif
  req.cwd = pwd ();
  req_file = [tempname() '_octalab_mo_req.json'];
  res_file = [tempname() '_octalab_mo_res.json'];
  fid = fopen (req_file, 'w');
  fwrite (fid, jsonencode (req));
  fclose (fid);
  cmd = sprintf ('"%s" "%s" %s "%s" "%s"', py_exe, cli, mode, req_file, res_file);
  [status, output] = system (cmd);
  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('%s: invocation failed (%d): %s', caller, status, strtrim (output));
    endif
    res = jsondecode (fileread (res_file));
    if (~res.ok)
      error ('%s: %s', caller, res.error);
    endif
  unwind_protect_cleanup
    if (exist (req_file, 'file')); delete (req_file); endif
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
