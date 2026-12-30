"""Build a Schur operator from 1D sine modes. The online state lives on 4n-4 cells."""
from __future__ import annotations
from fractions import Fraction as F
from runtime import require
from grid_study import kernel, np, reduced_prediction
from scipy.fft import dstn
from scipy.linalg import cho_factor, cho_solve, eigh_tridiagonal
from certificate import IntegerVerifier, canonical
from minimax import formula


def separable(g, h):
    """Independent fast full solution on this square with sidewise constant Robin data."""
    n = g.n
    require(n >= 3, "Need interior cells")
    beta = g.beta(h)
    def modes(left, right):
        diag = np.full(n,2.)
        diag[0], diag[-1] = 1+left, 1+right
        return eigh_tridiagonal(diag, -np.ones(n-1))
    lamx, X = modes(*beta[:2])
    lamy, Y = modes(*beta[2:])
    spectrum = Y.T @ g.b.reshape(n,n) @ X
    return (Y @ (spectrum/(lamy[:,None]+lamx)) @ X.T).ravel()


class BoundaryCache:
    def __init__(self, g, basis, reference=F(5,13)):
        self.g = g
        n = self.n = g.n
        require(3 <= n <= 512 and F(1,5) <= reference <= 5, "Invalid reference")
        self.model = kernel.Reduced(g, basis)
        self.ref = canonical(reference) if isinstance(reference,F) else F(float(reference))
        self.worst = float(formula(n, self.ref, F(1)))
        hb = [float(reference)]*4
        self.s = float(g.beta(hb)[0])
        self.base = separable(g,hb)
        self.B = np.unique(np.concatenate(g.ids))
        self.side = np.stack([np.isin(self.B, ids) for ids in g.ids],axis=1).astype(float)
        m = self.B.size
        require(m == 4*n-4, "Unexpected boundary")
        # Dirichlet eigenvalues in the (n-2) by (n-2) interior.
        k = np.arange(1,n-1,dtype=float)
        lam = 4*np.sin(np.pi*k/(2*(n-1)))**2
        self.inv = 1/(lam[:,None]+lam)
        V = np.sin(np.pi/(n-1)*np.outer(k,k))*np.sqrt(2/(n-1))
        self.sine = V
        self.transfer = (self.inv*V[0]) @ V.T
        parallel = (V @ np.diag(self.inv @ (V[0]*V[0]))) @ V.T
        opposite = (V @ np.diag(self.inv @ (V[0]*V[-1]))) @ V.T
        corner = V @ (self.inv*np.outer(V[0],V[0])) @ V.T
        S = g.matrix(hb)[self.B,:][:,self.B].toarray()
        L,R,B,T = [np.searchsorted(self.B,side[1:-1]) for side in g.ids]
        for edge in (L,R,B,T):
            S[np.ix_(edge,edge)] -= parallel
        for a,b,block in [(L,R,opposite), (B,T,opposite), (L,B,corner), (R,B,corner[:,::-1]),
                          (L,T,corner[::-1,:]), (R,T,corner[::-1,::-1])]:
            S[np.ix_(a,b)] -= block
            S[np.ix_(b,a)] -= block.T
        self.S = (S+S.T)*.5
        G = cho_solve(cho_factor(self.S), np.eye(m))
        self.G = (G+G.T)*.5
        # The coarse space only uses the frozen basis and a constant trace.
        traces = np.column_stack([np.ones(m), self.model.V[self.B]])
        U, sig, _ = np.linalg.svd(traces, full_matrices=False)
        self.W = U[:,sig > sig[0]*1e-12]
        self.coarse = self.W.T @ self.S @ self.W
        self.verify = IntegerVerifier(g)

    def extend(self, b):
        """Lift arbitrary boundary data to a field with zero interior Laplacian."""
        z = np.empty((self.n,self.n))
        z.ravel()[self.B] = b
        if self.n <= 96:
            V, M = self.sine, self.transfer
            a = V.T @ np.stack((z[1:-1,0],z[1:-1,-1],z[0,1:-1],z[-1,1:-1]),axis=1)
            x = V @ (a[:,0,None]*M+a[:,1,None]*M[:,::-1])
            y = V @ (a[:,2,None]*M+a[:,3,None]*M[:,::-1])
            z[1:-1,1:-1] = x+y.T
            return z.ravel()
        f = np.zeros_like(self.inv)
        f[:,0] += z[1:-1,0]
        f[:,-1] += z[1:-1,-1]
        f[0,:] += z[0,1:-1]
        f[-1,:] += z[-1,1:-1]
        z[1:-1,1:-1] = dstn(self.inv*dstn(f,type=1,norm="ortho"),type=1,norm="ortho")
        return z.ravel()

    def state(self, h):
        return BoundaryState(self,h)


class BoundaryState:
    """Prepare one prediction. Only integer certificates decide whether to stop."""
    def __init__(self, cache, h):
        self.cache = c = cache
        self.h = kernel.checked_h(h).copy()
        self.pred,_ = reduced_prediction(c.model,self.h)
        self.check = c.verify.prepare(self.h,self.pred)
        self.delta = c.side @ (c.g.beta(self.h)-c.s)
        p = self.pred[c.B]
        self.shift = c.G @ (self.delta*p)
        self.v = c.base[c.B]-p-self.shift
        self.rhs = self.delta*self.v
        self.u = np.zeros_like(p)
        self.steps = 0
        self.method = "reference"
        self.r = self.rhs.copy()
        self.direction = None
        self.gamma = None

    def norm_factor(self):
        """Evaluate the separately reported worst-case reference bound."""
        v = self.cache.base-self.pred-self.cache.extend(self.shift)
        return float(np.max(np.abs(v))) * self.cache.worst

    def mul(self, vec):
        return self.cache.S @ vec + self.delta*vec

    def project(self):
        W = self.cache.W
        H = self.cache.coarse + W.T @ (self.delta[:,None]*W)
        self.u = W @ np.linalg.solve(H, W.T @ self.rhs)
        self.r = self.rhs-self.mul(self.u)
        self.direction = self.gamma = None
        self.method = "project"

    def advance(self, count):
        """PCG for (S0 + D)u = D v_B. No full-solver fallback in this method."""
        require(type(count) is int and 1 <= count <= 24, "Invalid step count")
        done = 0
        for _ in range(count):
            z = self.cache.G @ self.r
            gamma = float(z @ self.r)
            if not np.isfinite(gamma) or gamma <= 1.e-60:
                break
            direction = z if self.direction is None else z+(gamma/self.gamma)*self.direction
            w = self.mul(direction)
            inner = float(direction@w)
            if not np.isfinite(inner) or inner <= 0:
                break
            ratio = gamma/inner
            self.u += ratio*direction
            self.r -= ratio*w
            self.gamma, self.direction = gamma,direction
            self.steps += 1
            done += 1
        self.method = "pcg"
        return done

    def direct(self):
        mat = self.cache.S.copy()
        mat.flat[::len(mat)+1] += self.delta
        self.u = cho_solve(cho_factor(mat), self.rhs)
        self.r = self.rhs-self.mul(self.u)
        self.method = "direct"

    def candidate(self):
        return self.cache.base-self.cache.extend(self.shift+self.u)
