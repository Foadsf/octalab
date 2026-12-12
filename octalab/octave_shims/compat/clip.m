% SPDX-License-Identifier: GPL-3.0-or-later
function Y = clip (X, lo, hi)
  % CLIP  Clamp array values to [lo, hi] (MATLAB R2024b+ compatible).
  Y = min (max (X, lo), hi);
endfunction
