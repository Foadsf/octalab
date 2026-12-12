% SPDX-License-Identifier: GPL-3.0-or-later
function h = yline (yval, varargin)
  % YLINE  Draw horizontal reference line(s) at y = yval (MATLAB R2018b+ compatible).
  was_hold = ishold ();
  hold on;
  xl = xlim ();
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
  h = gobjects (numel (yval), 1);
  for i = 1:numel (yval)
    h(i) = plot (xl, [yval(i) yval(i)], ls, extra{:});
    if (~isempty (lbl))
      text (xl(2), yval(i), [' ' lbl], 'HorizontalAlignment', 'right', 'VerticalAlignment', 'bottom');
    endif
  endfor
  if (~was_hold)
    hold off;
  endif
endfunction
