/* SPDX-License-Identifier: GPL-3.0-or-later
 * The packed runtime as section __DATA,__octalab_sfx, where octalab_launcher.c looks for it.
 * Zig's linker has no -sectcreate. Assemble with -I <directory of payload.sect>.
 */
    .section __DATA,__octalab_sfx,regular,no_dead_strip
    .globl _octalab_sfx_payload
    .p2align 4
_octalab_sfx_payload:
    .incbin "payload.sect"
