"""Projected one-sided edge excess and its exact active-edge curvature."""
import numpy as np

from ws5_gorget_edge import edge_lengths


EDGE_WEIGHT = 1.


class RelativeEdgePenalty:
    def __init__(self, rest, reference, starts, basis, edges, weight=EDGE_WEIGHT):
        self.weight = weight
        self.edges = edges
        self.rest_floor = np.maximum(edge_lengths(rest, edges), .25)
        self.target_lengths = edge_lengths(reference, edges)
        u, v = edges
        self.start_vectors = starts[:, v] - starts[:, u]
        rows = np.arange(starts.size).reshape(starts.shape)
        self.edge_basis = basis[rows[:, v].ravel()] - basis[rows[:, u].ravel()]

    def value(self, lengths):
        excess = np.maximum(0., (lengths - self.target_lengths) / self.rest_floor)
        return .5 * self.weight * float(np.sum(excess**2))

    def projected(self, coefficients):
        vectors = self.start_vectors + (self.edge_basis @ coefficients).reshape(self.start_vectors.shape)
        lengths = np.linalg.norm(vectors, axis=-1)
        excess = np.maximum(0., (lengths - self.target_lengths) / self.rest_floor)
        scale = np.divide(excess, lengths * self.rest_floor, out=np.zeros_like(lengths), where=lengths > 0.)
        gradient = self.edge_basis.T @ (self.weight * scale[..., None] * vectors).ravel()
        return .5 * self.weight * float(np.sum(excess**2)), gradient

    def hessian_vector_at_trim(self):
        vectors = self.start_vectors
        lengths = np.linalg.norm(vectors, axis=-1)
        active = lengths > self.target_lengths
        unit = np.divide(vectors, lengths[..., None], out=np.zeros_like(vectors), where=active[..., None])
        ratio = np.divide(self.target_lengths, lengths, out=np.ones_like(lengths), where=active)
        factor = self.weight * active / self.rest_floor**2

        def apply(direction):
            displacement = (self.edge_basis @ direction).reshape(vectors.shape)
            parallel = np.sum(unit * displacement, axis=-1, keepdims=True) * unit
            response = factor[..., None] * (parallel + (1. - ratio[..., None]) * (displacement - parallel))
            return self.edge_basis.T @ response.ravel()

        return apply
