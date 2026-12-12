% SPDX-License-Identifier: GPL-3.0-or-later
function out = sim (model_name, varargin)
  % SIM  Simulate an OctaLink (Simulink-style) model from GNU Octave.
  %
  %   out = sim ('mwe_dc_motor')
  %   out = sim ('mwe_dc_motor', 'StopTime', '5', 'Backend', 'python')
  %
  % Returns a MATLAB Simulink.SimulationOutput-compatible struct with:
  %   out.tout        - N x 1 time vector
  %   out.yout        - N x M output matrix (first/primary scope signals)
  %   out.signals     - struct of all logged signals by name
  %   out.ModelName   - resolved model name
  %   out.StopTime    - simulation stop time
  %   out.Solver      - solver identifier
  %   out.Backend     - execution backend ('python' or 'octave')
  %   out.ErrorMessage - empty on success

  if (nargin < 1 || ~ischar (model_name))
    error ('sim: first argument must be a model name or path to an OctaLink .json model.');
  endif

  py_exe = getenv ('OCTALAB_PYTHON');
  runner = getenv ('OCTALAB_SIM_CLI');
  if (isempty (py_exe) || isempty (runner))
    error ('sim: OCTALAB_PYTHON / OCTALAB_SIM_CLI not configured. Launch via OctaLab.');
  endif

  opts = struct ();
  opts.model = model_name;
  opts.cwd = pwd ();
  opts.params = struct ();

  if (mod (numel (varargin), 2) ~= 0)
    error ('sim: options must be Name, Value pairs (e.g. ''StopTime'', ''5'').');
  endif
  for k = 1:2:numel (varargin)
    key = char (varargin{k});
    val = varargin{k + 1};
    if (isnumeric (val))
      val = num2str (val);
    endif
    opts.params.(key) = char (val);
  endfor

  % Capture numeric scalar/vector variables from caller workspace for model workspace sync
  ws_vars = struct ();
  try
    w = evalin ('caller', 'whos ()');
    for k = 1:numel (w)
      nm = w(k).name;
      if (strncmp (nm, '__octalab_', 10))
        continue;
      endif
      if (strcmp (w(k).class, 'double') && prod (w(k).size) <= 64 && ~w(k).complex)
        v = evalin ('caller', nm);
        if (isscalar (v))
          ws_vars.(nm) = double (v);
        elseif (isvector (v))
          ws_vars.(nm) = double (v(:).');
        endif
      endif
    endfor
  catch
  end_try_catch
  opts.workspace = ws_vars;

  req_file = [tempname() '_octalab_sim_req.json'];
  res_file = [tempname() '_octalab_sim_res.json'];
  fid = fopen (req_file, 'w');
  fwrite (fid, jsonencode (opts));
  fclose (fid);

  cmd = sprintf ('"%s" "%s" run "%s" "%s"', py_exe, runner, req_file, res_file);
  [status, output] = system (cmd);

  unwind_protect
    if (status ~= 0 || ~exist (res_file, 'file'))
      error ('sim: simulation failed (%d): %s', status, strtrim (output));
    endif
    raw = fileread (res_file);
    data = jsondecode (raw);
    if (~isfield (data, 'ok') || ~data.ok)
      msg = 'unknown error';
      if (isfield (data, 'error'))
        msg = data.error;
      endif
      error ('sim: %s', msg);
    endif

    out = struct ();
    out.tout = data.tout(:);
    if (isempty (data.yout))
      out.yout = [];
    else
      out.yout = data.yout;
    endif
    out.signals = data.signals;
    out.ModelName = data.model_name;
    out.ModelPath = data.model_path;
    out.StopTime = data.stop_time;
    out.Solver = data.solver;
    out.Backend = data.backend;
    out.ErrorMessage = '';
  unwind_protect_cleanup
    if (exist (req_file, 'file')); delete (req_file); endif
    if (exist (res_file, 'file')); delete (res_file); endif
  end_unwind_protect
endfunction
