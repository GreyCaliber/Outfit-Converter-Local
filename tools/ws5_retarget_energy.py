"""Shape, hinge and frozen-witness contact energies for shared-slider fitting."""
import numpy as np


def edge_frames(verts, tris):
    points = verts[tris]
    a = points[:, 1] - points[:, 0]
    b = points[:, 2] - points[:, 0]
    return a, b


class DegenerateGeometry(ValueError):
    """An energy term has an undefined direction at this trial position."""


def unit(vectors):
    length = np.linalg.norm(vectors, axis=1, keepdims=True)
    if np.any(length <= 1e-12):
        raise DegenerateGeometry("Degenerate edge or triangle in energy evaluation")
    return vectors / length, length


def unit_adjoint(direction, length, adjoint):
    return (adjoint - direction * np.sum(direction * adjoint, axis=1, keepdims=True)) / length


def accumulate(verts, tris, da, db):
    gradient = np.zeros_like(verts, dtype=float)
    np.add.at(gradient, tris[:, 0], -da - db)
    np.add.at(gradient, tris[:, 1], da)
    np.add.at(gradient, tris[:, 2], db)
    return gradient


class GarmentEnergy:
    """Triangle ARAP and signed rest-dihedral energy with per-face stiffness."""

    def __init__(self, rest, tris, stiffness=1.):
        rest, tris = np.asarray(rest, dtype=float), np.asarray(tris, dtype=int)
        self.tris = tris
        a, b = edge_frames(rest, tris)
        e, length = unit(a)
        _, normal_length = unit(np.cross(a, b))
        frame = np.zeros((len(tris), 2, 2))
        frame[:, 0, 0] = length[:, 0]
        frame[:, 0, 1] = np.sum(e * b, axis=1)
        frame[:, 1, 1] = normal_length[:, 0] / length[:, 0]
        self.inverse = np.linalg.inv(frame)
        stiffness = np.broadcast_to(np.asarray(stiffness, dtype=float), (len(tris),))
        if np.any(stiffness < 0) or not np.isfinite(stiffness).all():
            raise ValueError("Stiffness must be finite and nonnegative")
        self.area = normal_length[:, 0] * .5 * stiffness
        incident = {}
        for face, tri in enumerate(tris):
            for u, v in zip(tri, np.roll(tri, -1)):
                incident.setdefault((min(u, v), max(u, v)), []).append((face, u, v))
        hinges = [(fs[0][0], fs[1][0], fs[0][1], fs[0][2]) for fs in incident.values()
                  if len(fs) == 2 and fs[0][1:] == fs[1][1:][::-1]]
        self.hinges = np.array(hinges, dtype=int).reshape(-1, 4)
        self.skipped_hinges = sum(len(fs) > 1 for fs in incident.values()) - len(hinges)
        i, j, u, v = self.hinges.T
        normal, _ = unit(np.cross(a, b))
        edge, edge_length = unit(rest[v] - rest[u])
        self.rest_dihedral = self.dihedral(normal[i], normal[j], edge)
        self.hinge_weight = edge_length[:, 0] * .5 * (stiffness[i] + stiffness[j])

    @staticmethod
    def dihedral(n1, n2, edge):
        return np.column_stack((np.sum(n1 * n2, axis=1),
                                np.sum(edge * np.cross(n1, n2), axis=1)))

    def shape(self, verts):
        a, b = edge_frames(verts, self.tris)
        deformation = np.stack((a, b), axis=-1) @ self.inverse
        u, _, v = np.linalg.svd(deformation, full_matrices=False)
        residual = deformation - u @ v
        gradient = (self.area[:, None, None] * residual) @ self.inverse.transpose(0, 2, 1)
        energy = .5 * np.sum(self.area[:, None, None] * residual**2)
        return float(energy), accumulate(verts, self.tris, gradient[:, :, 0], gradient[:, :, 1])

    def bending(self, verts):
        a, b = edge_frames(verts, self.tris)
        normal, area = unit(np.cross(a, b))
        i, j, u, v = self.hinges.T
        edge, length = unit(verts[v] - verts[u])
        n1, n2 = normal[i], normal[j]
        error = self.dihedral(n1, n2, edge) - self.rest_dihedral
        scalar, signed = (self.hinge_weight[:, None] * error).T[:, :, None]
        energy = .5 * np.sum(self.hinge_weight[:, None] * error**2)
        adjoint = np.zeros_like(normal)
        np.add.at(adjoint, i, scalar * n2 + signed * np.cross(n2, edge))
        np.add.at(adjoint, j, scalar * n1 + signed * np.cross(edge, n1))
        face = unit_adjoint(normal, area, adjoint)
        grad = accumulate(verts, self.tris, np.cross(b, face), np.cross(face, a))
        hinge = unit_adjoint(edge, length, signed * np.cross(n1, n2))
        np.add.at(grad, u, -hinge)
        np.add.at(grad, v, hinge)
        return float(energy), grad


def contact(verts, samples, origin, normals, signed_distance, target):
    """Quadratic one-sided recovery with fixed sample witnesses for a trial step."""
    gap = signed_distance + np.sum((samples @ verts - origin) * normals, axis=1)
    deficit = np.maximum(target - gap, 0.)
    gradient = samples.T @ (-deficit[:, None] * normals)
    return float(.5 * deficit @ deficit), gradient
