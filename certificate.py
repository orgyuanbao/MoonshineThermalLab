"""Outward integer enclosures for the square grid. No inverse in the verifier."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction as F
from math import gcd
from operator import index
from runtime import require
import numpy as np

Q = 1 << 52
LIMIT = 1 << 60


def canonical(value):
    require(isinstance(value,F), "A rational number is required")
    return F(index(value.numerator),index(value.denominator))


def status(lo, hi, tau):
    lo, hi, tau = index(lo), index(hi), canonical(tau)
    require(0 <= lo <= hi and tau >= 0, "Invalid interval or tolerance")
    cut = tau.numerator * Q
    if hi * tau.denominator <= cut:
        return "accept"
    if lo * tau.denominator > cut:
        return "exceed"
    return "unresolved"


def scaled(vector, size):
    arr = np.asarray(vector, dtype=np.float64)
    require(arr.shape == (size,) and np.isfinite(arr).all() and
            float(np.max(np.abs(arr))) <= 16., "Outside the supported numerical envelope")
    # Q is a power of two. The product of a finite binary64 value and Q
    # in this range is exact. The distance to the rounded integer is <= 1/2.
    return np.rint(arr * Q).astype(np.int64)


def load_bounds(n, supplied):
    """Enclose BOTH exact rectangle integrals and the stored binary64 load."""
    pos = np.arange(n, dtype=np.int64)*5

    def width(a, b):
        return np.maximum(0, np.minimum(pos+5, b*n)-np.maximum(pos, a*n))

    f, g = width(1, 2), width(3, 4)
    num = (np.outer(f,f)+2*np.outer(g,g)).reshape(-1)
    den = 25*n*n
    require(int(num.max()) <= 50 and int(num.sum()) == 3*n*n, "Heat source changed")
    require(supplied.shape == (n*n,) and np.isfinite(supplied).all() and
            np.all((supplied >= 0) & (supplied <= 1)), "Unsupported load")
    l = np.minimum((Q*num)//den, np.floor(Q*supplied).astype(np.int64))
    u = np.maximum((Q*num+den-1)//den, np.ceil(Q*supplied).astype(np.int64))
    require(int(np.max(u-l)) <= 8, "Cannot identify the grid heat source")
    return l, u


def fraction_faces(n, h):
    """Integer numerator/denominator of beta for the exact binary inputs."""
    require(len(h) == 4, "Supply four heat transfer coefficients")
    faces = []
    for a in h:
        value = float(a)
        require(0.2 <= value <= 5, "Heat transfer coefficient outside [0.2, 5]")
        num, den = value.as_integer_ratio()
        faces.append((2*num, 2*n*den+num))
    return faces


def diagonal(face, ids):
    num, den = 0, 1
    for side in ids:
        p, q = face[side]
        num, den = num*q+p*den, den*q
    common = gcd(num, den)
    return num//common, den//common


@dataclass(frozen=True)
class Enclosure:
    lo: int
    hi: int
    location: int
    direction: int
    shift_lower: int
    shift_upper: int
    curvature_lower: int
    curvature_upper: int

    def summary(self):
        return {"raw_lo": self.lo, "raw_hi": self.hi, "location": self.location,
                "sign": self.direction, "shifts": [self.shift_lower, self.shift_upper],
                "curvatures": [self.curvature_lower, self.curvature_upper]}


class IntegerVerifier:
    """Spatial sub- and supersolutions. Python big integers on the boundary."""
    def __init__(self, geometry):
        n = self.n = geometry.n
        require(type(n) is int and 3 <= n <= 512, "Supported grids: 3,...,512")
        coord = np.arange(n, dtype=np.int64)
        parabola = coord*(n-1-coord)
        self.phi = (parabola[:,None]+parabola[None,:]).reshape(-1)
        self.phimax = int(self.phi.max())
        self.low, self.high = load_bounds(n, geometry.b)
        self.K = geometry.K.astype(np.int64)
        self.cells = np.unique(np.concatenate(geometry.ids))
        require(len(self.cells) == 4*n-4, "Invalid boundary")
        mask = np.zeros(n*n, dtype=np.uint8)
        for side, ids in enumerate(geometry.ids):
            mask[ids] |= 1 << side
        self.groups = []
        for value in sorted(set(mask[self.cells].tolist())):
            sides = tuple(i for i in range(4) if value & (1 << i))
            indices = np.nonzero(mask == value)[0]
            self.groups.append((sides, indices, self.phi[indices].tolist(), 4-n*len(sides)))
        check = 4-n*np.array([int(bits).bit_count() for bits in mask],dtype=np.int64)
        require(np.array_equal(self.K @ self.phi, check), "Invalid grid Laplacian")

    def prepare(self, h, pred):
        faces = fraction_faces(self.n, h)
        return Prepared(self, scaled(pred, self.n**2),
                        [diagonal(faces, sides) for sides, _, _, _ in self.groups])

    def enclose(self, h, pred, candidate):
        return self.prepare(h,pred).assess(candidate)


class Prepared:
    def __init__(self, grid, p, D):
        self.grid, self.p, self.D = grid, p, D

    def assess(self, candidate):
        return self.from_ints(scaled(candidate, self.grid.n**2))

    def from_ints(self, x):
        grid, n = self.grid, self.grid.n
        require(x.dtype == np.int64 and x.shape == self.p.shape and
                int(x.min()) >= -16*Q and int(x.max()) <= 16*Q, "Invalid fixed-point candidate")
        # abs(Kx) <= 8 * 16 * Q. All int64 sums below stay below 2^62.
        flux = grid.K @ x
        cminus, cplus = grid.low-flux, grid.high-flux
        sl = cminus.reshape(n,n)[1:-1,1:-1]
        su = cplus.reshape(n,n)[1:-1,1:-1]
        al = max(0, (-int(sl.min()) + 3)//4)
        au = max(0, (int(su.max()) + 3)//4)
        require(max(al,au)*(grid.phimax+2*n) < LIMIT, "Curvature outside safe range")
        ll, uu = None, None
        for (_,ids,phi,k), (num,den) in zip(grid.groups, self.D):
            # .tolist() is essential: the products with den require Python ints.
            for z, l, u, f in zip(x[ids].tolist(), cminus[ids].tolist(), cplus[ids].tolist(), phi):
                a = ((l+al*k)*den)//num - z + al*f
                b = -((au*k-u)*den//num) - z - au*f
                if ll is None or a < ll:
                    ll = a
                if uu is None or b > uu:
                    uu = b
        diff = x-self.p
        low, high = diff-al*grid.phi, diff+au*grid.phi
        ip, im = int(np.argmax(low)), int(np.argmin(high))
        plus = int(low[ip])+ll-1
        minus = -int(high[im])-uu-1
        lo = max(0, plus, minus)
        hi = max(int(high.max())+uu+1, -int(low.min())-ll+1)
        require(0 <= lo <= hi, "Inconsistent enclosure")
        return Enclosure(lo, hi, ip if plus >= minus else im, 1 if plus >= minus else -1,
                         ll, uu, al, au)
