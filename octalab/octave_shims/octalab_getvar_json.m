% SPDX-License-Identifier: GPL-3.0-or-later
function out_json = octalab_getvar_json (varname, max_rows, max_cols)
  % Fetch a 2D preview/edit grid for a workspace variable as JSON.
  if (nargin < 2)
    max_rows = 200;
  endif
  if (nargin < 3)
    max_cols = 50;
  endif

  res = struct ();
  res.name = varname;
  res.ok = false;
  res.error = '';

  try
    val = evalin ('caller', varname);
    res.class = class (val);
    res.size = size (val);
    res.ndims = ndims (val);
    res.is_struct = isstruct (val);
    res.is_cell = iscell (val);
    res.is_numeric = isnumeric (val) || islogical (val);
    res.is_char = ischar (val);

    if (isstruct (val) && isscalar (val))
      fn = fieldnames (val);
      nrows = min (numel (fn), max_rows);
      rows_out = cell (nrows, 1);
      for r = 1:nrows
        f = fn{r};
        fv = val.(f);
        sz_s = strjoin (arrayfun (@num2str, size (fv), 'UniformOutput', false), 'x');
        if ((isnumeric (fv) || islogical (fv)) && isscalar (fv))
          prev = sprintf ('%.8g', double (fv));
        elseif (ischar (fv) && rows (fv) <= 1)
          prev = fv;
        else
          prev = sprintf ('<%s %s>', sz_s, class (fv));
        endif
        rows_out{r} = {f, prev, sz_s, class(fv)};
      endfor
      res.columns = {'Field', 'Value', 'Size', 'Class'};
      res.rows = rows_out;
      res.editable = false;
      res.ok = true;
    elseif (isnumeric (val) || islogical (val))
      nr = min (size (val, 1), max_rows);
      nc = min (size (val, 2), max_cols);
      rows_out = cell (nr, 1);
      for r = 1:nr
        row_cells = cell (1, nc);
        for c = 1:nc
          v = val(r, c);
          if (iscomplex (v))
            row_cells{c} = sprintf ('%.8g%+.8gi', real (v), imag (v));
          else
            row_cells{c} = sprintf ('%.10g', double (v));
          endif
        endfor
        rows_out{r} = row_cells;
      endfor
      res.columns = arrayfun (@num2str, 1:nc, 'UniformOutput', false);
      res.rows = rows_out;
      res.editable = (ndims (val) <= 2);
      res.ok = true;
    elseif (iscell (val))
      nr = min (size (val, 1), max_rows);
      nc = min (size (val, 2), max_cols);
      rows_out = cell (nr, 1);
      for r = 1:nr
        row_cells = cell (1, nc);
        for c = 1:nc
          v = val{r, c};
          if (ischar (v))
            row_cells{c} = v;
          elseif (isnumeric (v) && isscalar (v))
            row_cells{c} = sprintf ('%.8g', double (v));
          else
            sz_s = strjoin (arrayfun (@num2str, size (v), 'UniformOutput', false), 'x');
            row_cells{c} = sprintf ('<%s %s>', sz_s, class (v));
          endif
        endfor
        rows_out{r} = row_cells;
      endfor
      res.columns = arrayfun (@num2str, 1:nc, 'UniformOutput', false);
      res.rows = rows_out;
      res.editable = false;
      res.ok = true;
    elseif (ischar (val))
      nr = min (rows (val), max_rows);
      rows_out = cell (nr, 1);
      for r = 1:nr
        rows_out{r} = {strtrim(val(r, :))};
      endfor
      res.columns = {'Text'};
      res.rows = rows_out;
      res.editable = (rows (val) <= 1);
      res.ok = true;
    else
      res.columns = {'Summary'};
      res.rows = {{disp (val)}};
      res.editable = false;
      res.ok = true;
    endif
  catch err
    res.ok = false;
    res.error = err.message;
  end_try_catch

  out_json = jsonencode (res);
endfunction
