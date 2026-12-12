% SPDX-License-Identifier: GPL-3.0-or-later
function mustBeNumeric (A)
  if (~isnumeric (A))
    error ('MATLAB:validators:mustBeNumeric', 'Value must be numeric.');
  endif
endfunction
