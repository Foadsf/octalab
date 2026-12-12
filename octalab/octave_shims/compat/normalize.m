% SPDX-License-Identifier: GPL-3.0-or-later
function Y = normalize (X, varargin)
  % NORMALIZE  Normalize array (default z-score, or 'range', 'norm', 'scale', 'center').
  method = 'zscore';
  if (numel (varargin) >= 1 && ischar (varargin{1}))
    method = lower (varargin{1});
  endif
  switch (method)
    case 'zscore'
      mu = mean (X);
      s = std (X);
      s(s == 0) = 1;
      Y = (X - mu) ./ s;
    case 'range'
      lo = min (X);
      hi = max (X);
      span = hi - lo;
      span(span == 0) = 1;
      Y = (X - lo) ./ span;
    case 'center'
      Y = X - mean (X);
    case 'norm'
      nrm = sqrt (sum (X .^ 2));
      nrm(nrm == 0) = 1;
      Y = X ./ nrm;
    otherwise
      Y = (X - mean (X)) ./ std (X);
  endswitch
endfunction
