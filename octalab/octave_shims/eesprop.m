% SPDX-License-Identifier: GPL-3.0-or-later
function props = eesprop (fluid, varargin)
  % EESPROP  Evaluate thermophysical properties for any of LibreSolvE's 70+ fluids.
  %
  %   p = eesprop ('Water', 'T', 500, 'P', 8000)
  %   p = eesprop ('R134a', 'T', -10, 'x', 1)
  %   p = eesprop ('AirH2O', 'T', 25, 'P', 101.325, 'R', 0.5)
  %   p = eesprop ('Water', 'T', 500, 'P', 8000, 'UnitSystem', 'SI C kPa kJ mass')
  %
  % Returns a struct with T, P, V, Density, H, U, S, Cp, Cv, Quality, SoundSpeed,
  % Viscosity, Conductivity, Prandtl, Phase, etc.
  if (nargin < 3 || ~ischar (fluid) || mod (numel (varargin), 2) ~= 0)
    error ('eesprop: usage eesprop(fluid, prop1, val1, prop2, val2, ...).');
  endif
  req = struct ('fluid', fluid, 'unit_system', '');
  req.inputs = {};
  for k = 1:2:numel (varargin)
    key = char (varargin{k});
    val = varargin{k + 1};
    if (strcmpi (key, 'unitsystem') || strcmpi (key, 'units'))
      req.unit_system = char (val);
    else
      if (~(isnumeric (val) && isreal (val) && isscalar (val)))
        error ('eesprop: property value for %s must be a real scalar.', key);
      endif
      req.inputs{end+1} = struct ('name', key, 'kind', 'number', 'text', sprintf ('%.17g', double (val)));
    endif
  endfor
  res = octalab_libresolve_invoke ('eesprop', 'prop', req);
  props = res.properties;
  props.UnitSystem = res.unitSystem;
endfunction
