% SPDX-License-Identifier: GPL-3.0-or-later
function out = buckinghampi (spec, repeating)
  % BUCKINGHAMPI  Exact Buckingham Pi dimensional analysis over Q via LibreSolvE.
  %
  %   r = buckinghampi ('F_D[N], rho[kg/m^3], V[m/s], D[m], mu[Pa-s], g[m/s^2]', 'rho, V, D')
  %   r = buckinghampi ('t[s], L[m], m[kg], g[m/s^2]')
  if (nargin < 1 || ~ischar (spec))
    error ('buckinghampi: first argument must be a variable-with-units specification string.');
  endif
  if (nargin < 2)
    repeating = '';
  endif
  req = struct ('spec', spec, 'repeating', char (repeating));
  res = octalab_libresolve_invoke ('buckinghampi', 'pi', req);
  out = rmfield (res, 'ok');
endfunction
