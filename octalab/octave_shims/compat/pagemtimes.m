% SPDX-License-Identifier: GPL-3.0-or-later
function C = pagemtimes (A, B)
  % PAGEMTIMES  MATLAB-compatible page-wise matrix multiplication for 3-D arrays.
  if (ndims (A) <= 2 && ndims (B) <= 2)
    C = A * B;
    return;
  endif
  pa = size (A, 3);
  pb = size (B, 3);
  pages = max (pa, pb);
  C = zeros (size (A, 1), size (B, 2), pages);
  for k = 1:pages
    Ak = A(:, :, min (k, pa));
    Bk = B(:, :, min (k, pb));
    C(:, :, k) = Ak * Bk;
  endfor
endfunction
