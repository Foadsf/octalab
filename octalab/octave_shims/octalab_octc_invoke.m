% SPDX-License-Identifier: GPL-3.0-or-later
function res = octalab_octc_invoke (mode, args)
  % Internal helper invoking octalab/octc_cli.py from octc(), mcc(), and codegen().
  py_exe = getenv ('OCTALAB_PYTHON');
  cli = getenv ('OCTALAB_OCTC_CLI');
  if (isempty (py_exe) || isempty (cli))
    error ('%s: OCTALAB_PYTHON / OCTALAB_OCTC_CLI not configured. Launch via OctaLab.', mode);
  endif

  str_args = cell (1, numel (args));
  for k = 1:numel (args)
    v = args{k};
    if (isnumeric (v))
      str_args{k} = num2str (v);
    else
      str_args{k} = char (v);
    endif
  endfor

  req = struct ('cwd', pwd (), 'args', {str_args});
  req_file = [tempname() '_octalab_octc_req.json'];
  res_file = [tempname() '_octalab_octc_res.json'];
  fid = fopen (req_file, 'w');
  fwrite (fid, jsonencode (req));
  fclose (fid);

  cmd = sprintf ('"%s" "%s" %s "%s" "%s"', py_exe, cli, mode, req_file, res_file);
  [status, output] = system (cmd);

  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('%s: invocation failed (%d): %s', mode, status, strtrim (output));
    endif
    res = jsondecode (fileread (res_file));
    if (isfield (res, 'stdout') && ~isempty (res.stdout))
      fprintf ('%s', res.stdout);
      if (res.stdout(end) ~= sprintf ('\n'))
        fprintf ('\n');
      endif
    endif
    if (isfield (res, 'stderr') && ~isempty (res.stderr))
      fprintf ('%s', res.stderr);
      if (res.stderr(end) ~= sprintf ('\n'))
        fprintf ('\n');
      endif
    endif
    if (~isfield (res, 'ok') || ~res.ok)
      msg = 'compilation failed';
      if (isfield (res, 'error') && ~isempty (res.error))
        msg = res.error;
      endif
      error ('%s: %s', mode, msg);
    endif
    if (isfield (res, 'output_path') && ~isempty (res.output_path))
      fprintf ('[%s] Output: %s\n', mode, res.output_path);
    endif
    if (isfield (res, 'open_file') && ~isempty (res.open_file) && strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
      octalab_emit_event ('edit', struct ('file', res.open_file));
    endif
  unwind_protect_cleanup
    if (exist (req_file, 'file')); delete (req_file); endif
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
