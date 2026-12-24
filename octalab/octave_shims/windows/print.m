% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = print (varargin)
  % PRINT  GNU Octave's print, which on Windows can also save a figure that is not shown.
  % There octave-cli draws with fltk, which only prints figures that are on the screen, and
  % octave-gui with qt, which prints nothing on Qt's offscreen platform. OctaLab's own
  % figures are never on the screen, so gnuplot draws those. Everything else goes to
  % GNU Octave's print unchanged.
  original = getappdata (0, 'octalab_original_print');
  fh = figure_to_print (varargin);
  toolkit = '';
  if (~isempty (fh))
    toolkit = get (fh, '__graphics_toolkit__');
  endif
  off_screen = (strcmp (toolkit, 'fltk') && strcmp (get (fh, 'visible'), 'off')) ...
               || (strcmp (toolkit, 'qt') && strcmp (getenv ('QT_QPA_PLATFORM'), 'offscreen'));
  if (~(off_screen || strcmp (toolkit, 'gnuplot')) ...
      || ~any (strcmp (available_graphics_toolkits (), 'gnuplot')))
    [varargout{1:nargout}] = original (varargin{:});
    return;
  endif

  warning ('off', 'Octave:gnuplot-graphics', 'local');
  unwind_protect
    if (off_screen)
      graphics_toolkit (fh, 'gnuplot');
    endif
    [varargout{1:nargout}] = octalab_print_with_gnuplot (fh, varargin{:});
  unwind_protect_cleanup
    if (off_screen && ishghandle (fh))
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
