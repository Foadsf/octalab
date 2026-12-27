% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = libresolve (action)
  % LIBRESOLVE  Show or install the LibreSolvE CLI (`lse`) that OctaLab uses.
  %
  %   libresolve            shows the version and executable path
  %   libresolve install    downloads and SHA-256-verifies the monolithic CLI into OctaLab's tools folder
  if (nargin < 1)
    action = 'status';
  endif
  if (~any (strcmp (action, {'status', 'install'})))
    error ('libresolve: use ''libresolve'' or ''libresolve install''.');
  endif
  if (strcmp (action, 'install'))
    printf ('Downloading and verifying LibreSolvE CLI...\n'); fflush (stdout);
  endif
  res = octalab_libresolve_invoke ('libresolve', action, struct ());
  if (nargout > 0)
    varargout{1} = rmfield (res, 'ok');
  elseif (res.installed)
    printf ('LibreSolvE %s\n', res.text);
  else
    printf ('%s\n', res.text);
  endif
endfunction
