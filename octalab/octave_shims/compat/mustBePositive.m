% SPDX-License-Identifier: GPL-3.0-or-later
function mustBePositive (A)
  if (~isnumeric (A) || any (A(:) <= 0))
    error ('MATLAB:validators:mustBePositive', 'Value must be positive.');
  endif
endfunction
