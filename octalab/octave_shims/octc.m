% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = octc (varargin)
  % OCTC  Invoke the ahead-of-time GNU Octave native compiler (Foadsf/octc).
  %
  % Examples:
  %   octc doctor
  %   octc targets
  %   octc build prog.m
  %   octc build prog.m --target linux-x64 -O3
  %   octc emit-c prog.m -o prog.c
  %   octc run prog.m
  if (isempty (varargin))
    octalab_emit_event ('compiler', struct ());
    return;
  endif
  res = octalab_octc_invoke ('octc', varargin);
  if (nargout > 0)
    varargout{1} = res;
  endif
endfunction
