# SPDX-License-Identifier: GPL-3.0-or-later
"""Canonical integration tests for LibreSolvE CLI (`lse`) in OctaLab."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from octalab import libresolve_bridge as bridge
from octalab.discovery import discover_octaves
from octalab.kernel import OctaveKernel
from octalab.profile import ensure_profile

REPO_ROOT = Path(__file__).resolve().parent.parent


def _require_lse_or_skip(tc: unittest.TestCase) -> None:
    if bridge.discover_libresolve() is None:
        if os.environ.get("OCTALAB_REQUIRE_LIBRESOLVE") == "1":
            tc.fail("OCTALAB_REQUIRE_LIBRESOLVE=1 is set, but LibreSolvE CLI ('lse') was not found.")
        tc.skipTest("LibreSolvE CLI ('lse') not installed.")


class LibreSolvEBridgeTests(unittest.TestCase):
    def test_explicit_override_never_falls_back(self):
        old_ab = os.environ.get("OCTALAB_LIBRESOLVE")
        old_lk = os.environ.get("OCTALINK_LIBRESOLVE")
        try:
            os.environ["OCTALAB_LIBRESOLVE"] = "/nonexistent/lse_missing"
            os.environ.pop("OCTALINK_LIBRESOLVE", None)
            self.assertIsNone(bridge.discover_libresolve())
            st = bridge.status()
            self.assertFalse(st["installed"])
            self.assertIn("OCTALAB_LIBRESOLVE", st["text"])
        finally:
            if old_ab is None:
                os.environ.pop("OCTALAB_LIBRESOLVE", None)
            else:
                os.environ["OCTALAB_LIBRESOLVE"] = old_ab
            if old_lk is None:
                os.environ.pop("OCTALINK_LIBRESOLVE", None)
            else:
                os.environ["OCTALINK_LIBRESOLVE"] = old_lk

    def test_sha256_mismatch_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake_lse"
            fake.write_bytes(b"not a real binary")
            with self.assertRaises(RuntimeError) as ctx:
                bridge.install_libresolve_release(binary=fake)
            self.assertIn("SHA-256 mismatch", str(ctx.exception))

    def test_bridge_solve_prop_and_buckingham_pi(self):
        _require_lse_or_skip(self)
        solved = bridge.solve_model("x + y = 10\nx - y = 4")
        self.assertAlmostEqual(solved["variables"]["x"]["value"], 7.0, places=9)
        self.assertAlmostEqual(solved["variables"]["y"]["value"], 3.0, places=9)

        props = bridge.fluid_properties("Water", {"T": 500.0, "P": 8000.0})
        self.assertAlmostEqual(props["properties"]["H"], 3399.37259, places=2)

        pi = bridge.buckingham_pi("t[s], L[m], m[kg], g[m/s^2]")
        self.assertEqual(pi["piGroupCount"], 1)

        # Native binary .EEZ export, solve, and lossless patch round-trip
        with tempfile.TemporaryDirectory(prefix="octalab-eez-") as tmp:
            eez_path = Path(tmp) / "cycle.eez"
            bridge.patch_ees_file(eez_path, "$UnitSystem SI C kPa kJ mass\nT = 500 [C]\nP = 8000 [kPa]\nh = Enthalpy(Water, T=T, P=P)\n")
            self.assertTrue(bridge.is_binary_ees_file(eez_path))
            res_eez = bridge.solve_model(str(eez_path))
            self.assertAlmostEqual(res_eez["variables"]["h"]["value"], 3399.37259, places=2)
            # Losslessly patch equations inside the binary .EEZ and re-solve
            bridge.patch_ees_file(eez_path, "$UnitSystem SI C kPa kJ mass\nT = 600 [C]\nP = 8000 [kPa]\nh = Enthalpy(Water, T=T, P=P)\n")
            res_eez2 = bridge.solve_model(str(eez_path))
            self.assertGreater(res_eez2["variables"]["h"]["value"], 3600.0)

    def test_octave_shims_and_sim_with_libresolve_block(self):
        _require_lse_or_skip(self)
        installs = discover_octaves()
        if not installs:
            self.skipTest("GNU Octave not installed.")
        with tempfile.TemporaryDirectory(prefix="octalab-lse-test-") as tmp:
            prof = ensure_profile(installs[0].profile_tag, custom_root=Path(tmp))
            kernel = OctaveKernel(install=installs[0], profile=prof, embed_figures=False)
            kernel.start()
            try:
                res = kernel.execute(
                    "st = libresolve(); assert(st.installed); "
                    "s = solveees('x + y = 10; x - y = 4'); "
                    "assert(abs(s.values.x - 7) < 1e-9 && abs(s.values.y - 3) < 1e-9); "
                    "p = eesprop('Water', 'T', 500, 'P', 8000); "
                    "assert(abs(p.H - 3399.37259) < 1e-2); "
                    "r = buckinghampi('t[s], L[m], m[kg], g[m/s^2]'); "
                    "assert(r.piGroupCount == 1); "
                    "simout = sim('libresolve_steam_turbine', 'StopTime', 1.0, 'FixedStep', 0.25); "
                    "assert(numel(simout.tout) >= 5 && max(simout.yout(:,1)) > 6000); "
                    "printf('OCTALAB_LSE_SHIMS_OK\\n');"
                )
                self.assertTrue(res.ok, f"Octave shim test failed:\n{res.output}\n{res.error}")
                self.assertIn("OCTALAB_LSE_SHIMS_OK", res.output)
            finally:
                kernel.stop()


if __name__ == "__main__":
    unittest.main()
