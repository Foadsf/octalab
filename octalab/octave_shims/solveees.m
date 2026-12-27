% SPDX-License-Identifier: GPL-3.0-or-later
function out = solveees (model, varargin)
  % SOLVEEES  Solve an EES / LibreSolvE equation model (.lse/.ees or inline equations).
  %
  %   out = solveees ('SteamTurbineStage.lse')
  %   out = solveees ('SteamTurbineStage.lse', 'Parameters', struct ('P_in', 9000))
  %   out = solveees ('x + y = 10; x - y = 4')
  %   out = solveees ('model.lse', 'AutoUnits', true)
  %
  % Returns a struct with fields:
  %   values          struct mapping each solved variable name to its scalar double
  %   units           struct mapping each solved variable name to its unit string
  %   names           cell array of original EES variable names
  %   unit_system     active EES unit system string
  %   units_consistent logical dimensional consistency flag
  %   elapsed_ms      solver wall time in milliseconds
  if (nargin < 1 || ~ischar (model))
    error ('solveees: first argument must be a .lse/.ees filename or inline EES equation string.');
  endif
  req = struct ('model', model);
  req.parameters = {};
  req.options = {};
  if (mod (numel (varargin), 2) ~= 0)
    error ('solveees: options must be given as name, value pairs.');
  endif
  for k = 1:2:numel (varargin)
    key = char (varargin{k});
    val = varargin{k + 1};
    if (strcmpi (key, 'parameters'))
      req.parameters = lse_pairs_of (val, 'Parameters');
    else
      req.options{end+1} = lse_record_of (key, val);
    endif
  endfor
  data = octalab_libresolve_invoke ('solveees', 'solve', req);

  out = struct ();
  out.model = data.model;
  out.elapsed_ms = data.elapsed_ms;
  out.unit_system = data.unit_system;
  out.units_consistent = logical (data.units_consistent);
  out.names = cellstr (data.names);
  fields = cellstr (data.fields);
  units_cell = cellstr (data.units);
  vals = data.values(:);
  out.values = struct ();
  out.units = struct ();
  for k = 1:numel (fields)
    out.values.(fields{k}) = vals(k);
    out.units.(fields{k}) = units_cell{k};
  endfor
  out.pi_groups = data.pi_groups;
endfunction

function records = lse_pairs_of (value, option)
  if (isstruct (value) && isscalar (value))
    names = fieldnames (value);
    values = struct2cell (value);
  elseif (iscell (value) && mod (numel (value), 2) == 0)
    names = value(1:2:end);
    values = value(2:2:end);
  else
    error ('solveees: %s must be a struct or a cell of name, value pairs.', option);
  endif
  records = cell (1, numel (names));
  for k = 1:numel (names)
    records{k} = lse_record_of (names{k}, values{k});
  endfor
endfunction

function r = lse_record_of (name, value)
  if (ischar (value))
    r = struct ('name', name, 'kind', 'text', 'text', value);
  elseif ((isnumeric (value) || islogical (value)) && isreal (value) && isscalar (value))
    r = struct ('name', name, 'kind', 'number', 'text', sprintf ('%.17g', double (value)));
  else
    error ('solveees: option/parameter %s must be a scalar number, logical, or string.', name);
  endif
endfunction
