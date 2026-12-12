% SPDX-License-Identifier: GPL-3.0-or-later
function out_json = octalab_pkg_json ()
  % Return installed GNU Octave Forge packages as JSON for the Add-On/Toolbox Manager.
  pkgs = pkg ('list');
  items = cell (1, numel (pkgs));
  for k = 1:numel (pkgs)
    p = pkgs{k};
    e = struct ();
    e.name = p.name;
    e.version = p.version;
    e.loaded = logical (p.loaded);
    if (isfield (p, 'description'))
      d = strrep (strrep (char (p.description), char (13), ' '), char (10), ' ');
      e.description = strtrim (d);
    else
      e.description = '';
    endif
    items{k} = e;
  endfor
  out_json = jsonencode (items);
endfunction
