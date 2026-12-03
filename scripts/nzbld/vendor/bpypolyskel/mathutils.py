"""Minimal pure-Python stand-in for Blender's `mathutils` (only what bpypolyskel uses).

Lets the vendored straight-skeleton library run in the project venv without Blender.
"""
import math


class Vector:
    __slots__ = ("_v",)

    def __init__(self, seq=(0.0, 0.0)):
        self._v = [float(a) for a in seq]

    # --- access -----------------------------------------------------------------
    def __len__(self):
        return len(self._v)

    def __iter__(self):
        return iter(self._v)

    def __getitem__(self, i):
        return self._v[i]

    def __setitem__(self, i, val):
        self._v[i] = float(val)

    @property
    def x(self):
        return self._v[0]

    @x.setter
    def x(self, val):
        self._v[0] = float(val)

    @property
    def y(self):
        return self._v[1]

    @y.setter
    def y(self, val):
        self._v[1] = float(val)

    @property
    def z(self):
        return self._v[2] if len(self._v) > 2 else 0.0

    @z.setter
    def z(self, val):
        if len(self._v) > 2:
            self._v[2] = float(val)
        else:
            self._v.append(float(val))

    @property
    def xy(self):
        return Vector(self._v[:2])

    def copy(self):
        return Vector(self._v)

    def freeze(self):
        return self

    def to_tuple(self, *a):
        return tuple(self._v)

    # --- arithmetic -------------------------------------------------------------
    def _other(self, o):
        return o._v if isinstance(o, Vector) else list(o)

    def __add__(self, o):
        ov = self._other(o)
        return Vector([a + b for a, b in zip(self._v, ov)])

    __radd__ = __add__

    def __sub__(self, o):
        ov = self._other(o)
        return Vector([a - b for a, b in zip(self._v, ov)])

    def __rsub__(self, o):
        ov = self._other(o)
        return Vector([b - a for a, b in zip(self._v, ov)])

    def __mul__(self, s):
        if isinstance(s, Vector):
            return sum(a * b for a, b in zip(self._v, s._v))
        return Vector([a * s for a in self._v])

    def __rmul__(self, s):
        return self.__mul__(s)

    def __truediv__(self, s):
        return Vector([a / s for a in self._v])

    def __neg__(self):
        return Vector([-a for a in self._v])

    def __eq__(self, o):
        if not isinstance(o, Vector):
            try:
                o = Vector(o)
            except Exception:
                return False
        return len(o._v) == len(self._v) and all(a == b for a, b in zip(self._v, o._v))

    def __ne__(self, o):
        return not self.__eq__(o)

    def __hash__(self):
        return hash(tuple(self._v))

    def __repr__(self):
        return "Vector(%s)" % (", ".join("%.4f" % a for a in self._v))

    # --- geometry ---------------------------------------------------------------
    @property
    def length(self):
        return math.sqrt(sum(a * a for a in self._v))

    @property
    def magnitude(self):
        return self.length

    @property
    def length_squared(self):
        return sum(a * a for a in self._v)

    def normalized(self):
        l = self.length
        if l == 0.0:
            return Vector([0.0] * len(self._v))
        return Vector([a / l for a in self._v])

    def normalize(self):
        l = self.length
        if l != 0.0:
            self._v = [a / l for a in self._v]

    def dot(self, o):
        return sum(a * b for a, b in zip(self._v, self._other(o)))

    def cross(self, o):
        ov = self._other(o)
        if len(self._v) == 2:
            return self._v[0] * ov[1] - self._v[1] * ov[0]
        a, b = self._v, ov
        return Vector((a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]))


class _Geometry:
    @staticmethod
    def intersect_point_line(pt, l1, l2):
        p = Vector(pt)
        a = Vector(l1)
        b = Vector(l2)
        ab = b - a
        d = ab.length_squared
        if d == 0.0:
            return a.copy(), 0.0
        t = (p - a).dot(ab) / d
        return a + ab * t, t


geometry = _Geometry()
