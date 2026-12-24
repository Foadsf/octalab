% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = print (varargin)
  % PRINT  GNU Octave's print, which on Windows can also save a figure that is not shown.
  % There octave-cli draws with fltk, and fltk only prints figures that are on the screen.
  % OctaLab's own figures never are, so gnuplot draws those. Everything else goes to
  % GNU Octave's print unchanged.
  original = getappdata (0, 'octalab_original_print');
  fh = figure_to_print (varargin);
  toolkit = '';
  if (~isempty (fh))
    toolkit = get (fh, '__graphics_toolkit__');
  endif
  hidden_fltk = strcmp (toolkit, 'fltk') && strcmp (get (fh, 'visible'), 'off');
  if (~(hidden_fltk || strcmp (toolkit, 'gnuplot')) ...
      || ~any (strcmp (available_graphics_toolkits (), 'gnuplot')))
    [varargout{1:nargout}] = original (varargin{:});
    return;
  endif

  warning ('off', 'Octave:gnuplot-graphics', 'local');
  unwind_protect
    if (hidden_fltk)
      graphics_toolkit (fh, 'gnuplot');
    endif
    [varargout{1:nargout}] = octalab_print_with_gnuplot (fh, varargin{:});
  unwind_protect_cleanup
    if (hidden_fltk && ishghandle (fh))
      graphics_toolkit (fh, toolkit);
    endif
  end_unwind_protect
endfunction

function fh = figure_to_print (args)
  % The figure that GNU Octave's print takes from these arguments
  fh = get (0, 'currentfigure');
  if (~isempty (args) && isscalar (args{1}) && isfigure (args{1}))
    fh = args{1};
    return;
  endif
  for k = 1:numel (args)
    if (ischar (args{k}))
      number = regexp (args{k}, '^-f(\d+)$', 'tokens', 'once');
      if (~isempty (number))
        fh = str2double (number{1});
      endif
    endif
  endfor
  if (~isempty (fh) && ~isfigure (fh))
    fh = [];
  endif
endfunction
