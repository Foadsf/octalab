% SPDX-License-Identifier: GPL-3.0-or-later
function varargout = compilemodelica (model, varargin)
  % COMPILEMODELICA  Compile a Modelica model to an FMU with JModelica.
  %
  %   compilemodelica ('Motor.mo')                    writes Motor.fmu
  %   compilemodelica ('Library.mo', 'Library.Motor')
  %   info = compilemodelica ('Motor.mo', 'Motor', 'Output', 'build/motor.fmu')
  %   info = compilemodelica ('Motor.fmu')            only describes the FMU
  %
  % Prints the model's inputs, outputs and parameters, or returns them in a struct
  % with the fields fmu, model_class, states, inputs, outputs and parameters.
  if (nargin < 1 || ~ischar (model))
    error ('compilemodelica: first argument must be a .mo or .fmu file.');
  endif
  req = struct ('model', model, 'class', '', 'output', '');
  if (mod (numel (varargin), 2) == 1)
    req.class = char (varargin{1});
    varargin(1) = [];
  endif
  for k = 1:2:numel (varargin)
    if (~strcmpi (varargin{k}, 'Output'))
      error ('compilemodelica: unknown option %s. Use Output.', char (varargin{k}));
    endif
    req.output = char (varargin{k + 1});
  endfor
  info = octalab_modelica_invoke ('compilemodelica', 'compile', req);
  info = rmfield (info, 'ok');
  if (nargout > 0)
    varargout{1} = info;
    return;
  endif
  printf ('[compilemodelica] Output: %s\n', info.fmu);
  print_ports ('Inputs', info.inputs);
  print_ports ('Outputs', info.outputs);
  if (~isempty (info.parameters))
    printf ('  Parameters:\n');
    for k = 1:numel (info.parameters)
      p = info.parameters(k);
      unit = '';
      if (~isempty (p.unit)); unit = [' ' p.unit]; endif
      printf ('    %s = %s%s  %s\n', p.name, p.start, unit, p.description);
    endfor
  endif
endfunction

function print_ports (label, ports)
  if (isempty (ports))
    printf ('  %s: none\n', label);
  else
    printf ('  %s: %s\n', label, strjoin ({ports.name}, ', '));
  endif
endfunction
