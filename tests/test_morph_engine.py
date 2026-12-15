import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _import_morph_engine():
    import MorphEngine
    return MorphEngine


class TestSmoothDeltaOutliers(unittest.TestCase):
    def setUp(self):
        try:
            self.me = _import_morph_engine()
            import numpy as np
            self.np = np
        except Exception as e:
            self.skipTest(f"MorphEngine not importable in this environment: {e}")

    def _make_engine(self):
        np = self.np
        engine = object.__new__(self.me.MorphConformEngine)

        class _Ref:
            fwd_dir = np.array([0.0, 1.0, 0.0], dtype=np.float32)

        engine.ref = _Ref()
        return engine

    def _make_star_mesh(self, np, edge_len=4.0, rest_sd=1.19):
        # Center vertex 0 at +rest_sd above a body triangle at y=0,
        # surrounded by 4 coarse neighbors spaced by edge_len.
        verts = np.array([
            [0.0, rest_sd, 0.0],
            [-edge_len, rest_sd, 0.0],
            [edge_len, rest_sd, 0.0],
            [0.0, rest_sd, edge_len],
            [0.0, rest_sd, -edge_len],
        ], dtype=np.float32)
        tris = np.array([
            [0, 1, 3],
            [0, 3, 2],
            [0, 2, 4],
            [0, 4, 1],
        ], dtype=np.int32)
        norms = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (len(verts), 1))
        topo = self.me.build_mesh_topology(verts, norms, tris, detect_charms=False)

        body_verts = np.array([
            [-1.0, 0.0, -1.0],
            [1.0, 0.0, -1.0],
            [0.0, 0.0, 1.0],
        ], dtype=np.float32)
        body_norms = np.tile(np.array([[0.0, 1.0, 0.0]], dtype=np.float32), (3, 1))
        binding = {
            "tri_vert_idx": np.zeros((len(verts), 3), dtype=np.int32),
            "tri_bary": np.tile(np.array([[1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0]], dtype=np.float32), (len(verts), 1)),
            "bound_base_pt": np.zeros((len(verts), 3), dtype=np.float32),
            "bound_rest_norm": norms.copy(),
            "base_signed": np.full(len(verts), rest_sd, dtype=np.float32),
        }
        return verts, topo, body_verts, body_norms, binding

    def test_preserves_curved_coarse_vertex_against_inward_pull(self):
        np = self.np
        engine = self._make_engine()
        verts, topo, body_verts, body_norms, binding = self._make_star_mesh(np, edge_len=4.0, rest_sd=1.19)

        # Body expands +5.0u outward along +Y; vertex 0 transports cleanly (+5.0u, staying +1.19u outside),
        # while coarse curved neighbors have smaller +Y deltas (+0.4u) so their 1-ring mean would pull v0 to -1.11u.
        morphed_body = body_verts + np.array([0.0, 5.0, 0.0], dtype=np.float32)
        body_surf = (morphed_body, body_norms)
        delta = np.array([
            [0.0, 5.0, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
        ], dtype=np.float32)

        smoothed = engine._smooth_delta_outliers(
            delta, topo, armor_verts=verts, binding=binding, body_surf=body_surf,
        )
        sd_after = float(smoothed[0, 1] + verts[0, 1] - 5.0)
        self.assertGreaterEqual(sd_after, 1.19 - 1e-5)

    def test_relaxes_outward_spike_without_crossing_rest_clearance(self):
        np = self.np
        engine = self._make_engine()
        verts, topo, body_verts, body_norms, binding = self._make_star_mesh(np, edge_len=4.0, rest_sd=1.19)

        morphed_body = body_verts + np.array([0.0, 5.0, 0.0], dtype=np.float32)
        body_surf = (morphed_body, body_norms)
        # Vertex 0 has an artificial +4.0u outward binding spike on top of the +5.0u body expansion.
        delta = np.array([
            [0.0, 9.0, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
            [0.0, 0.4, 0.0],
        ], dtype=np.float32)

        smoothed = engine._smooth_delta_outliers(
            delta, topo, armor_verts=verts, binding=binding, body_surf=body_surf,
        )
        sd_after = float(smoothed[0, 1] + verts[0, 1] - 5.0)
        self.assertLess(smoothed[0, 1], 9.0)
        self.assertGreaterEqual(sd_after, 1.19 - 1e-5)

    def test_smooths_tangential_spike_even_at_rest_clearance(self):
        np = self.np
        engine = self._make_engine()
        verts, topo, body_verts, body_norms, binding = self._make_star_mesh(np, edge_len=0.8, rest_sd=0.56)

        morphed_body = body_verts + np.array([0.0, 5.0, 0.0], dtype=np.float32)
        body_surf = (morphed_body, body_norms)
        # Vertex 0 sits at exact rest clearance (+0.56u) with a +3.64u tangential X spike,
        # while neighbors sit slightly lower (+0.46u). Tangential spike must still smooth cleanly.
        delta = np.array([
            [3.64, 5.0, 0.0],
            [0.0, 4.9, 0.0],
            [0.0, 4.9, 0.0],
            [0.0, 4.9, 0.0],
            [0.0, 4.9, 0.0],
        ], dtype=np.float32)

        smoothed = engine._smooth_delta_outliers(
            delta, topo, armor_verts=verts, binding=binding, body_surf=body_surf,
        )
        sd_after = float(smoothed[0, 1] + verts[0, 1] - 5.0)
        self.assertLess(smoothed[0, 0], 1.5)
        self.assertGreaterEqual(sd_after, 0.56 - 1e-5)


if __name__ == "__main__":
    unittest.main()
