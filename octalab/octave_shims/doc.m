% SPDX-License-Identifier: GPL-3.0-or-later
function doc (topic)
  % DOC  Open OctaLab's interactive Documentation Browser for topic.
  if (nargin < 1 || isempty (topic))
    topic = '';
  endif
  octalab_emit_event ('open_doc', struct ('topic', char (topic)));
endfunction
