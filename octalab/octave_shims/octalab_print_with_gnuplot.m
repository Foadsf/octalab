% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = octalab_print_with_gnuplot (fh, varargin)
  % Call GNU Octave's print with these arguments for figure FH, whose toolkit is gnuplot.
  % gnuplot only draws legends that legend() made while gnuplot was the default
  % toolkit. Draw such a copy for the picture and leave the user's legend as it is.
  original = getappdata (0, 'octalab_original_print');  % set where OctaLab has its own print
  if (isempty (original))
    original = @print;
  endif
  default = graphics_toolkit ();
  originals = [];
  copies = [];
  if (~strcmp (default, 'gnuplot'))
    originals = findall (fh, 'type', 'axes', 'tag', 'legend');
  endif
  current_figure = get (0, 'currentfigure');
  current_axes = get (fh, 'currentaxes');
  unwind_protect
    for h = originals(:).'
      if (~strcmp (get (h, 'visible'), 'on'))
        continue;
      endif
      ax = getappdata (h, '__axes_handle__');
      try
        set (h, 'tag', '');
        set (ax(1), '__legend_handle__', []);
        graphics_toolkit ('gnuplot');
        copies(end + 1) = legend (ax(1), get (h, 'string'), 'location', get (h, 'location'), ...
                                  'interpreter', get (h, 'interpreter'));
        % The axes' listener would lay the copy out as a legend of its own kind
        setappdata (copies(end), '__updating_layout__', true);
      catch
        % The picture is still useful without this legend
      end_try_catch
      graphics_toolkit (default);
      set (h, 'tag', 'legend');
    endfor
    for attempt = 1:8
      try
        [varargout{1:nargout}] = original (varargin{:});
        break;
      catch err
        % On Windows Octave waits only briefly for gnuplot to list its terminals.
        % On a busy computer gnuplot starts later than that; then ask again.
        if (attempt == 8 || isempty (strfind (err.message, 'is not available')))
          rethrow (err);
        endif
      end_try_catch
    endfor
  unwind_protect_cleanup
    graphics_toolkit (default);
    delete (copies(ishghandle (copies)));
    for h = originals(:).'
      ax = getappdata (h, '__axes_handle__');
      set (ax(1), '__legend_handle__', h);
    endfor
    set (fh, 'currentaxes', current_axes);
    set (0, 'currentfigure', current_figure);
  end_unwind_protect
endfunction
