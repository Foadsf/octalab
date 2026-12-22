% SPDX-License-Identifier: GPL-3.0-or-later
function out = simmodelica (model, varargin)
  % SIMMODELICA  Compile a Modelica model with JModelica and simulate it.
  %
  %   out = simmodelica ('BouncingBall.mo')
  %   out = simmodelica ('Library.mo', 'Library.Motor', 'StopTime', 5)
  %   out = simmodelica ('Motor.mo', 'Parameters', struct ('R', 2), 'Inputs', struct ('v', 12))
  %   out = simmodelica ('Modelica.Blocks.Examples.PID_Controller', 'StopTime', 4)
  %   out = simmodelica ('Motor.fmu', 'Inputs', struct ('v', 'sin(2*t)'))
  %
  % The model is a .mo or .fmu file, or a class of the Modelica Standard Library.
  % The class may be left out when the file defines one.
  %
  % Options:
  %   StopTime    end of the simulation; default: the model's experiment, or 1
  %   FixedStep   step size; default: StopTime/500
  %   Solver      'ode45' (default), 'rk4', 'ode23', 'sdirk4', 'ode2', 'ode1'
  %   Backend     'python' (default) or 'octave'
  %   Parameters  struct, or cell {'motor.J', 0.02, ...} for names with a dot
  %   Inputs      struct or cell; each value is a number, a two-column matrix
  %               [time, value], or an expression of t such as 'sin(2*t)'
  %   Variables   names to record beside the outputs, 'x, motor.phi' or a cell;
  %               default: the states and the model's own variables
  %
  % Returns a struct like that of sim (): tout, yout, signals, ModelName, StopTime,
  % Solver, Backend, ErrorMessage, and names, the Modelica name of each column of yout.
  if (nargin < 1 || ~ischar (model))
    error ('simmodelica: first argument must be a .mo file, an .fmu file or a library class.');
  endif
  req = struct ('model', model, 'class', '');
  if (mod (numel (varargin), 2) == 1)
    req.class = char (varargin{1});
    varargin(1) = [];
  endif
  req.options = {}; req.parameters = {}; req.inputs = {};
  for k = 1:2:numel (varargin)
    key = char (varargin{k});
    value = varargin{k + 1};
    switch (lower (key))
      case 'parameters'
        req.parameters = pairs_of (value, 'Parameters');
      case 'inputs'
        req.inputs = pairs_of (value, 'Inputs');
      otherwise
        if (iscell (value))
          value = strjoin (value, ', ');
        endif
        req.options{end+1} = record_of (key, value);
    endswitch
  endfor
  data = octalab_modelica_invoke ('simmodelica', 'simulate', req);

  out = struct ();
  out.tout = data.tout(:);
  out.yout = reshape (data.yout, numel (out.tout), []);
  out.names = cellstr (data.names);
  fields = cellstr (data.fields);
  out.signals = struct ();
  for k = 1:numel (fields)
    out.signals.(fields{k}) = out.yout(:, k);
  endfor
  out.ModelName = data.model_name;
  out.ModelPath = data.model_path;
  out.StopTime = data.stop_time;
  out.Solver = data.solver;
  out.Backend = data.backend;
  out.ErrorMessage = '';
  if (~isempty (data.note))
    fprintf ('simmodelica: %s\n', data.note);
  endif
endfunction

function records = pairs_of (value, option)
  if (isstruct (value) && isscalar (value))
    names = fieldnames (value);
    values = struct2cell (value);
  elseif (iscell (value) && mod (numel (value), 2) == 0)
    names = value(1:2:end);
    values = value(2:2:end);
  else
    error ('simmodelica: %s must be a struct or a cell of name, value pairs.', option);
  endif
  records = cell (1, numel (names));
  for k = 1:numel (names)
    records{k} = record_of (names{k}, values{k});
  endfor
endfunction

function r = record_of (name, value)
  % Numbers go as text, because jsonencode keeps only 15 digits.
  if (ischar (value))
    r = struct ('name', name, 'kind', 'text', 'text', value);
  elseif ((isnumeric (value) || islogical (value)) && isreal (value) && isscalar (value))
    r = struct ('name', name, 'kind', 'number', 'text', sprintf ('%.17g', double (value)));
  elseif (isnumeric (value) && isreal (value) && ndims (value) == 2 && ~isempty (value))
    r = struct ('name', name, 'kind', 'matrix', 'text', mat2str (double (value), 17));
  else
    error ('simmodelica: the value of %s must be a real number, a matrix or text.', name);
  endif
endfunction
