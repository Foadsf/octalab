% SPDX-License-Identifier: GPL-3.0-or-later
function mustBeNonempty (A)
  if (isempty (A))
    error ('MATLAB:validators:mustBeNonempty', 'Value must not be empty.');
  endif
endfunction
