% SPDX-License-Identifier: GPL-3.0-or-later
function exportgraphics (obj, filename, varargin)
  % EXPORTGRAPHICS  Save figure or axes to PNG/PDF/SVG/EPS (MATLAB R2020a+ compatible).
  dpi = 300;
  for k = 1:2:numel (varargin)
    if (k + 1 <= numel (varargin) && strcmpi (varargin{k}, 'Resolution'))
      dpi = varargin{k + 1};
    endif
  endfor
  if (strcmp (get (obj, 'type'), 'axes'))
    fh = get (obj, 'parent');
  else
    fh = obj;
  endif
  [~, ~, ext] = fileparts (filename);
  ext = lower (ext);
  if (strcmp (ext, '.pdf'))
    dev = '-dpdf';
  elseif (strcmp (ext, '.svg'))
    dev = '-dsvg';
  elseif (strcmp (ext, '.eps'))
    dev = '-depsc';
  else
    dev = '-dpng';
  endif
  print (fh, filename, dev, sprintf ('-r%d', round (dpi)));
endfunction
