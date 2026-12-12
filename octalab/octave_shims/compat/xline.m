% SPDX-License-Identifier: GPL-3.0-or-later
function h = xline (xval, varargin)
  % XLINE  Draw vertical reference line(s) at x = xval (MATLAB R2018b+ compatible).
  was_hold = ishold ();
  hold on;
  yl = ylim ();
  ls = '-';
  lbl = '';
  extra = {};
  k = 1;
  if (numel (varargin) >= 1 && ischar (varargin{1}) && numel (varargin{1}) <= 4 ...
      && all (ismember (varargin{1}, 'rgbcmykw-:.o+*xsd^v<>ph')))
    ls = varargin{1};
    k = 2;
  endif
  if (numel (varargin) >= k && ischar (varargin{k}) && (numel (varargin) - k) == 0)
    lbl = varargin{k};
    k = k + 1;
  endif
  if (k <= numel (varargin))
    extra = varargin(k:end);
  endif
  h = gobjects (numel (xval), 1);
  for i = 1:numel (xval)
    h(i) = plot ([xval(i) xval(i)], yl, ls, extra{:});
    if (~isempty (lbl))
      text (xval(i), yl(2), [' ' lbl], 'VerticalAlignment', 'top');
    endif
  endfor
  if (~was_hold)
    hold off;
  endif
endfunction
