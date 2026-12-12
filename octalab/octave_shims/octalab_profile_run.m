% SPDX-License-Identifier: GPL-3.0-or-later
function out_json = octalab_profile_run (code_file)
  % OCTALAB_PROFILE_RUN  Profile a MATLAB/Octave script and return MATLAB Profiler JSON.
  profile ('clear');
  profile ('on');
  err_msg = '';
  t0 = tic ();
  try
    run (code_file);
  catch err
    err_msg = err.message;
  end_try_catch
  elapsed = toc (t0);
  profile ('off');
  info = profile ('info');
  ft = info.FunctionTable;
  rows = cell (1, numel (ft));
  for k = 1:numel (ft)
    r = struct ();
    r.name = ft(k).FunctionName;
    r.calls = double (ft(k).NumCalls);
    r.total_time = double (ft(k).TotalTime);
    self_t = r.total_time;
    if (isfield (ft(k), 'Children') && isstruct (ft(k).Children) && ~isempty (ft(k).Children))
      for ci = 1:numel (ft(k).Children)
        self_t = self_t - double (ft(k).Children(ci).TotalTime);
      endfor
    endif
    r.self_time = max (0, self_t);
    rows{k} = r;
  endfor
  res = struct ('ok', isempty (err_msg), 'error', err_msg, 'elapsed', elapsed, 'functions', {rows});
  out_json = jsonencode (res);
endfunction
