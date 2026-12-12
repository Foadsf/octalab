% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = codegen (varargin)
  % CODEGEN  MATLAB Coder-compatible frontend backed by `octc` (standalone C11 / native exe).
  %
  % Examples:
  %   codegen prog.m                    (emits standalone portable C11: prog.c)
  %   codegen prog.m -o out.c -report   (emits C11 and opens it in OctaLab Editor)
  %   codegen prog.m -config:exe        (compiles directly to native executable)
  if (isempty (varargin))
    if (strcmp (getenv ('OCTALAB_ACTIVE'), '1'))
      octalab_emit_event ('compiler', struct ('mode', 'emit-c'));
    else
      fprintf ('Usage: codegen prog.m [-o out.c] [-config:exe] [-report]\n');
    endif
    return;
  endif
  res = octalab_octc_invoke ('codegen', varargin);
  if (nargout > 0)
    varargout{1} = res;
  endif
endfunction
