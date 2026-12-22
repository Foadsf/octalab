% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = jmodelica (action)
  % JMODELICA  Show or install the JModelica compiler that OctaLab uses.
  %
  %   jmodelica            shows the version and where it is
  %   jmodelica install    downloads and verifies it into OctaLab's own tools directory
  if (nargin < 1)
    action = 'status';
  endif
  if (~any (strcmp (action, {'status', 'install'})))
    error ('jmodelica: use ''jmodelica'' or ''jmodelica install''.');
  endif
  if (strcmp (action, 'install'))
    printf ('Downloading and verifying JModelica...\n'); fflush (stdout);
  endif
  res = octalab_modelica_invoke ('jmodelica', action, struct ());
  if (nargout > 0)
    varargout{1} = rmfield (res, 'ok');
  elseif (res.installed)
    printf ('JModelica %s\n', res.text);
  else
    printf ('%s\n', res.text);
  endif
endfunction
