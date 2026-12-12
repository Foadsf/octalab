% SPDX-License-Identifier: GPL-3.0-or-later
function octalab_ver ()
  % Display MATLAB-style version and installed Toolbox / Octave Forge summary.
  fprintf ('--------------------------------------------------------------------------------\n');
  fprintf ('OctaLab (MATLAB + Simulink-style IDE on unmodified GNU Octave %s)\n', OCTAVE_VERSION ());
  fprintf ('Simulink Engine: OctaLink (unmodified vendor/octalink submodule)\n');
  fprintf ('AOT Compiler / Coder: octc (mcc & codegen via Foadsf/octc)\n');
  fprintf ('--------------------------------------------------------------------------------\n');
  pkgs = pkg ('list');
  for k = 1:numel (pkgs)
    p = pkgs{k};
    flag = ' ';
    if (p.loaded); flag = '*'; endif
    fprintf ('  [%s] %-26s Version %-10s\n', flag, p.name, p.version);
  endfor
  fprintf ('(%d Octave Forge toolboxes installed; * = loaded)\n', numel (pkgs));
endfunction
