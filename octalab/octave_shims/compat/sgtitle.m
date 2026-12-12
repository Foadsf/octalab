% SPDX-License-Identifier: GPL-3.0-or-later
function h = sgtitle (txt, varargin)
  % SGTITLE  Add a super-title above a grid of subplots (MATLAB R2018b+ compatible).
  ax = axes ('Position', [0 0 1 1], 'Visible', 'off', 'Tag', 'sgtitle_axes');
  h = text (0.5, 0.96, txt, 'HorizontalAlignment', 'center', ...
            'VerticalAlignment', 'top', 'FontWeight', 'bold', 'FontSize', 13, varargin{:});
endfunction
