% SPDX-License-Identifier: GPL-3.0-or-later
function y = smoothdata (x, varargin)
  % SMOOTHDATA  MATLAB-compatible noisy data smoothing ('movmean', 'movmedian', 'gaussian').
  method = 'movmean';
  win = max (3, round (numel (x) * 0.05));
  if (mod (win, 2) == 0); win = win + 1; endif
  for i = 1:numel (varargin)
    if (ischar (varargin{i}))
      method = lower (varargin{i});
    elseif (isnumeric (varargin{i}))
      win = varargin{i};
    endif
  endfor
  if (strcmp (method, 'movmedian'))
    y = movmedian (x, win);
  elseif (strcmp (method, 'gaussian'))
    is_row = isrow (x);
    v = x(:);
    half = floor ((win - 1) / 2);
    t = (-half:half)';
    sig = max (1e-6, win / 5);
    g = exp (-0.5 * (t / sig).^2);
    g = g / sum (g);
    y = conv (v, g, 'same');
    if (is_row); y = y.'; endif
  else
    y = movmean (x, win);
  endif
endfunction
