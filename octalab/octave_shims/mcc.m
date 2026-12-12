% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = mcc (varargin)
  % MCC  MATLAB Compiler-compatible frontend backed by `octc` (native AOT binary).
  %
  % Examples:
  %   mcc -m prog.m
  %   mcc -m prog.m -o my_app -d dist
  %   mcc -e gui_app.m              (Windows GUI-subsystem / --windowed)
  %   mcc -m prog.m --target linux-arm64 -O3
  if (isempty (varargin))
    if (strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
      octalab_emit_event ('compiler', struct ('mode', 'build'));
    else
      fprintf ('Usage: mcc -m prog.m [-o name] [-d outdir] [--target linux-x64]\n');
    endif
    return;
  endif
  res = octalab_octc_invoke ('mcc', varargin);
  if (nargout > 0)
    varargout{1} = res;
  endif
endfunction
