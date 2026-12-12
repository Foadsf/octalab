% SPDX-License-Identifier: GPL-3.0-or-later
function writematrix (M, filename, varargin)
  % WRITEMATRIX  Write numeric matrix to CSV/delimited text file.
  dlmwrite (filename, M, ',');
endfunction
