% SPDX-License-Identifier: GPL-3.0-or-later
function out_json = octalab_capture_figures (seq_id)
  % Capture all open Octave figures as high-DPI PNG files into OCTALAB_FIGURES_DIR.
  % Returns JSON metadata so OctaLab can dock/refresh them in MATLAB-style Figure tabs.
  if (nargin < 1)
    seq_id = 0;
  endif
  fig_dir = getenv ('OCTALAB_FIGURES_DIR');
  if (isempty (fig_dir) || ~exist (fig_dir, 'dir'))
    out_json = '[]';
    return;
  endif

  figs = findall (0, 'type', 'figure');
  if (isempty (figs))
    out_json = '[]';
    return;
  endif

  figs = sort (figs(:));
  entries = cell (1, numel (figs));
  idx = 0;

  for k = 1:numel (figs)
    fh = figs(k);
    try
      fnum = double (fh);
      fname = get (fh, 'name');
      if (isempty (fname))
        fname = sprintf ('Figure %d', round (fnum));
      endif
      ax = findall (fh, 'type', 'axes');
      if (~isempty (ax))
        ax = ax(~strcmp (get (ax, 'tag'), 'legend'));  % a legend is an axes too
      endif
      if (isempty (ax))
        % Skip empty figure shells with no plotted content
        continue;
      endif
      title_str = '';
      try
        t_h = get (ax(1), 'title');
        if (~isempty (t_h))
          title_str = get (t_h, 'string');
          if (iscell (title_str))
            title_str = strjoin (title_str, ' ');
          endif
        endif
      catch
      end_try_catch

      png_path = fullfile (fig_dir, sprintf ('fig_%d_%d.png', round (fnum), round (seq_id)));
      try
        if (strcmp (get (fh, '__graphics_toolkit__'), 'gnuplot'))
          print_with_gnuplot (fh, png_path);
        else
          print (fh, png_path, '-dpng', '-r150');
        endif
      catch
        if (any (strcmp (available_graphics_toolkits (), 'gnuplot')))
          warning ('off', 'Octave:gnuplot-graphics');
          graphics_toolkit (fh, 'gnuplot');
          print_with_gnuplot (fh, png_path);
        else
          rethrow (lasterror ());
        endif
      end_try_catch

      idx = idx + 1;
      e = struct ();
      e.handle = round (fnum);
      e.name = fname;
      e.title = title_str;
      e.axes_count = numel (ax);
      e.png_path = png_path;
      try
        e.xlim = double (get (ax(1), 'xlim'));
        e.ylim = double (get (ax(1), 'ylim'));
        lh = findall (ax(1), 'type', 'line');
        traces = {};
        for li = 1:min (numel (lh), 8)
          xd = double (get (lh(li), 'xdata'));
          yd = double (get (lh(li), 'ydata'));
          if (~isempty (xd) && numel (xd) == numel (yd))
            stride = max (1, ceil (numel (xd) / 400));
            tr = struct ('label', char (get (lh(li), 'displayname')), ...
                         'x', xd(1:stride:end), 'y', yd(1:stride:end));
            traces{end + 1} = tr;
          endif
        endfor
        e.traces = traces;
      catch
        e.traces = {};
      end_try_catch
      entries{idx} = e;
    catch
      % Best-effort per figure
    end_try_catch
  endfor

  entries = entries(1:idx);
  out_json = jsonencode (entries);
endfunction

function print_with_gnuplot (fh, png_path)
  % gnuplot only draws legends that legend() made while gnuplot was the default
  % toolkit. Draw such a copy for the picture and leave the user's legend as it is.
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
        print (fh, png_path, '-dpng', '-r150');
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
