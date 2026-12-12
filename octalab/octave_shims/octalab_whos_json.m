% SPDX-License-Identifier: GPL-3.0-or-later
function out_json = octalab_whos_json ()
  % Serialize the caller's workspace variables into JSON for OctaLab's Workspace browser.
  w = evalin ('caller', 'whos ()');
  items = cell (1, numel (w));
  idx = 0;
  for k = 1:numel (w)
    nm = w(k).name;
    % Skip internal OctaLab scratch symbols
    if (strncmp (nm, '__octalab_', 10))
      continue;
    endif
    idx = idx + 1;
    entry = struct ();
    entry.name = nm;
    entry.class = w(k).class;
    entry.size = w(k).size;
    entry.bytes = w(k).bytes;
    entry.complex = logical (w(k).complex);
    entry.sparse = logical (w(k).sparse);
    entry.value_preview = '';
    entry.min_val = '';
    entry.max_val = '';
    entry.editable = false;

    try
      val = evalin ('caller', nm);
      if (isnumeric (val) || islogical (val))
        entry.editable = (ndims (val) <= 2);
        if (isempty (val))
          entry.value_preview = '[]';
        elseif (isscalar (val))
          if (iscomplex (val))
            entry.value_preview = sprintf ('%.6g%+.6gi', real (val), imag (val));
          else
            entry.value_preview = sprintf ('%.6g', double (val));
          endif
          entry.min_val = entry.value_preview;
          entry.max_val = entry.value_preview;
        else
          if (numel (val) <= 6 && isvector (val) && isreal (val))
            entry.value_preview = ['[' strtrim(sprintf ('%.4g ', double (val(:).'))) ']'];
          else
            sz_str = strjoin (arrayfun (@num2str, size (val), 'UniformOutput', false), 'x');
            entry.value_preview = sprintf ('<%s %s>', sz_str, class (val));
          endif
          if (isreal (val) && numel (val) <= 1000000)
            vfin = double (val(:));
            entry.min_val = sprintf ('%.6g', min (vfin));
            entry.max_val = sprintf ('%.6g', max (vfin));
          endif
        endif
      elseif (ischar (val))
        entry.editable = (ndims (val) <= 2);
        if (rows (val) <= 1)
          s = val;
          if (numel (s) > 48)
            s = [s(1:45) '...'];
          endif
          entry.value_preview = ['''' s ''''];
        else
          entry.value_preview = sprintf ('<%dx%d char>', rows (val), columns (val));
        endif
      elseif (iscell (val))
        entry.editable = (ndims (val) <= 2);
        sz_str = strjoin (arrayfun (@num2str, size (val), 'UniformOutput', false), 'x');
        entry.value_preview = sprintf ('{%s cell}', sz_str);
      elseif (isstruct (val))
        fn = fieldnames (val);
        sz_str = strjoin (arrayfun (@num2str, size (val), 'UniformOutput', false), 'x');
        if (numel (fn) <= 4)
          entry.value_preview = sprintf ('<%s struct: %s>', sz_str, strjoin (fn.', ', '));
        else
          entry.value_preview = sprintf ('<%s struct (%d fields)>', sz_str, numel (fn));
        endif
      elseif (isa (val, 'function_handle'))
        entry.value_preview = func2str (val);
      else
        sz_str = strjoin (arrayfun (@num2str, size (val), 'UniformOutput', false), 'x');
        entry.value_preview = sprintf ('<%s %s>', sz_str, class (val));
      endif
    catch
      entry.value_preview = sprintf ('<%s>', w(k).class);
    end_try_catch

    items{idx} = entry;
  endfor

  items = items(1:idx);
  out_json = jsonencode (items);
endfunction
