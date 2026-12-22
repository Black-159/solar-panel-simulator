# Mathematical model

Equations and sources are in `docs/handoff.md`, sections 1 and 6. This file explains how the
engine solves them and why. Everything is at module level.

## Curve and characteristic points (`pv_engine/solver.py`)

The single-diode equation has I on both sides. With the diode voltage Vd = V + I*Rs it does not:

$$I(V_d) = I_L - I_0\left(e^{V_d/a} - 1\right) - \frac{V_d}{R_{sh}}, \qquad V(V_d) = V_d - I(V_d) R_s$$

So the curve needs no root solve. Only the special points do, and each has a bracket that the
physics guarantees, so Brent's method cannot diverge:

| Point | Equation | Bracket for Vd |
|---|---|---|
| Voc | I(Vd) = 0 | 0 to a ln(1 + I_L/I_0), the value without a shunt |
| Isc | V(Vd) = 0 | 0 to Voc |
| MPP | dP/dVd = I V' + V I' = 0 | Vd at Isc (slope > 0) to Voc (slope < 0) |

The MPP is a root of the slope, not a minimum of -P. P is flat at the maximum: an error e in P
hides an error of about sqrt(e) in V, so a minimiser would lose half the digits.

Irradiance 0 is a separate branch. Voc, Isc and Pmax are 0; fill factor and efficiency are
undefined and returned as null.

## Parameter estimation (`pv_engine/estimator.py`)

Five unknowns (I_L, I_0, Rs, Rsh, n) need five conditions. The datasheet gives four at STC: Isc,
Voc, the current at Vmp, and dP/dV = 0 there. **They do not determine n.** Many values of n
reproduce all four. The fifth condition is beta_voc: the model must give Voc + 2 K * beta_voc at 27 C.
If beta_voc is unknown, the user must supply n, and the result is labelled as an assumption.

pvlib solves all five equations at once with a Newton-type method, which needs a good initial
guess and fails on some of these modules. The engine reduces the problem instead:

1. For a fixed n and Rs, the three current equations are linear in I_L, I_0 and 1/Rsh.
   Subtracting the Voc equation removes I_L and leaves a 2x2 system. I_0 is scaled by exp(Voc/a),
   because I_0 is near 1e-10 A while the scaled unknown is of the order of Isc.
2. The remaining condition dP/dV = 0 is one equation in Rs. It is scanned over the possible range
   (0 to (Voc - Vmp)/Imp) and the sign change is refined with Brent.
3. The beta_voc condition is then one equation in n, scanned from 0.5 to 2.0 and refined the same way.

No initial guess is needed. Solutions with negative Rsh are rejected, and so are ambiguous cases.
The result is accepted only if a full simulation returns the datasheet values within 1e-6.

A fit below n = 1 is accepted with a warning: n absorbs model error and is not a measured
property of the junction.

## Assumptions

- Ns identical cells in series, uniform irradiance and cell temperature
- Rs and n do not change with operating conditions; Rsh is proportional to 1/G
- Spectral (air mass) modifier equal to 1
- Band gap 1.121 eV with -0.0002677 1/K, valid for crystalline silicon
