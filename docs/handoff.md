# Technical handoff

Everything here was looked up or computed on 22 Dec 2026. Anything that is only a recommendation says so.

## 1. Equations

All parameters are module level. `a = n * Ns * k * T / q` is in volts, T in kelvin.

Single-diode equation:

$$I = I_L - I_0\left[\exp\left(\frac{V + I R_s}{a}\right) - 1\right] - \frac{V + I R_s}{R_{sh}}$$

De Soto translation from reference conditions (G_ref = 1000 W/m2, T_ref = 298.15 K):

$$I_L = \frac{G}{G_{ref}}\left[I_{L,ref} + \alpha_{sc}(T - T_{ref})\right]$$

$$I_0 = I_{0,ref}\left(\frac{T}{T_{ref}}\right)^3 \exp\left[\frac{1}{k}\left(\frac{E_{g,ref}}{T_{ref}} - \frac{E_g(T)}{T}\right)\right]$$

$$E_g(T) = E_{g,ref}\left[1 - 0.0002677\,(T - T_{ref})\right]$$

$$R_{sh} = R_{sh,ref}\frac{G_{ref}}{G}, \qquad R_s = R_{s,ref}, \qquad a = a_{ref}\frac{T}{T_{ref}}$$

- E_g,ref = 1.121 eV for crystalline silicon. k in eV/K inside the exponent.
- alpha_sc in A/K, beta_voc in V/K. Datasheets often give %/K: convert, and make the unit explicit in the UI.
- Cell to module (Ns identical cells in series): V, Rs, Rsh and a scale by Ns; I_L and I_0 do not.
- The spectral (air mass) modifier is taken as 1. State this as an assumption.

## 2. Findings that affect the design

**pvlib's default fit is not reliable on this data.** `fit_desoto` with its default initial guess fails for KC175GT and KC50T, and works for KC200GT. With 30 starting points, 7 to 14 converge depending on the module, and every physical one lands on the same solution. The estimator therefore needs multi-start (or a bounded method) plus a check that all parameters are positive.

**Four datasheet values do not fix five parameters.** For KC200GT, every ideality factor from 0.8 to 1.4 reproduces Isc, Voc, Vmp and Imp to solver precision:

| n | Rs (ohm) | Rsh (ohm) | implied beta_voc (V/K) |
|---|---|---|---|
| 0.8 | 0.414 | 106 | -0.076 |
| 1.0 | 0.336 | 159 | -0.122 |
| 1.2 | 0.265 | 313 | -0.169 |
| 1.4 | 0.198 | 6328 | -0.215 |
| 1.5 | 0.166 | negative, rejected | -0.239 |

The fifth condition is the datasheet beta_voc (-0.123), which selects n = 1.003. Show this in the UI: without beta_voc, n is an assumption and must be labelled as one.

**Fitted n can fall slightly below 1** (KC50T: 0.9986). That is a product of the fit, not a physical claim. Warn, do not reject.

**Zero irradiance.** `calcparams_desoto` raises ZeroDivisionError for a scalar 0 and returns Rsh = inf for an array. In our engine G = 0 is a separate branch: I_L = 0, Voc = Isc = Pmax = 0, fill factor and efficiency undefined (null, never 0 or NaN).

## 3. Reference data

- `reference/datasheet_modules.json`: KC200GT, KC175GT, KC50T, with sources
- `reference/pvlib_reference.json`: fitted parameters, STC curve, and 36 operating points per module (50 to 1000 W/m2, 0 to 75 C)
- `reference/generate_reference.py`: rebuilds the second file using pvlib only

All three modules are multicrystalline Kyocera products, so agreement here says nothing about mono PERC, TOPCon or thin film. Add a modern mono module once its datasheet is in hand.

Fitted parameters at reference conditions:

| Module | I_L (A) | I_0 (A) | Rs (ohm) | Rsh (ohm) | a (V) | n |
|---|---|---|---|---|---|---|
| KC200GT | 8.22714 | 4.3707e-10 | 0.33511 | 160.50 | 1.39211 | 1.0034 |
| KC175GT | 8.11377 | 4.2062e-10 | 0.26455 | 90.03 | 1.23509 | 1.0015 |
| KC50T | 3.31189 | 2.0605e-10 | 0.52155 | 912.84 | 0.92367 | 0.9986 |

Model against the datasheet point at 800 W/m2 and 47 C cell temperature. The fit did not use this point, so it is a real check of the translation equations:

| Module | Voc | Isc | Vmp | Imp | Pmax |
|---|---|---|---|---|---|
| KC200GT | -0.16 % | +0.10 % | +2.13 % | -0.56 % | +1.71 % |
| KC175GT | -0.01 % | +0.02 % | +1.58 % | -0.59 % | +1.13 % |
| KC50T | -0.17 % | +0.06 % | +2.28 % | -0.12 % | +2.42 % |

This is datasheet agreement, not experimental validation. The model overestimates Vmp by about 2 % on all three. Report it, do not tune it away.

## 4. Tolerances (recommended)

| Check | Tolerance | Reason |
|---|---|---|
| Voc, Isc, Pmax vs pvlib | 1e-6 relative | pvlib's own methods agree to about 1e-13 here; this leaves room for our solver settings and is far below any sensor |
| Vmp, Imp vs pvlib | 1e-5 relative | power is flat at the maximum, so an error e in P gives about sqrt(e) in V. pvlib's own methods differ by up to 9e-9 |
| Equation residual on the curve | 1e-9 A | direct check of the root solver |
| Fit vs STC datasheet values | 1e-6 relative | four equations are met exactly, so only solver error remains |
| 800 W/m2, 47 C datasheet point | 1 % Voc and Isc, 3 % Vmp, Imp and Pmax | set after seeing the results above, so it guards against regressions and proves nothing about accuracy |

## 5. Suggested numerics

- Solve with the diode voltage Vd = V + I*Rs as the parameter. I(Vd) and V(Vd) are then explicit and no root solve is needed to draw the curve (Bishop's method). Use a bracketed solver (Brent) for Voc, Isc and I at a given V.
- MPP: solve dP/dVd = 0 with a bracketed root rather than minimising P, which loses half the digits.
- Return solver status, iterations and residual with every result.

## 6. Sources

1. W. De Soto, S. A. Klein, W. A. Beckman, "Improvement and validation of a model for photovoltaic array performance", Solar Energy 80 (2006) 78-88. https://doi.org/10.1016/j.solener.2005.06.010. An erratum was published in Solar Energy 81 (2007) no. 1.
2. Sandia PVPMC, De Soto five-parameter module model. https://pvpmc.sandia.gov/?p=406
3. Sandia PVPMC, single diode equivalent circuit models. https://pvpmc.sandia.gov/?p=404
4. pvlib, `calcparams_desoto`. https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.pvsystem.calcparams_desoto.html
5. pvlib, `fit_desoto`. https://pvlib-python.readthedocs.io/en/stable/reference/generated/pvlib.ivtools.sdm.fit_desoto.html
6. A. Dobos, "An Improved Coefficient Calculator for the California Energy Commission 6 Parameter Photovoltaic Module Model", J. Solar Energy Engineering 134 (2012) 021011. https://www.osti.gov/scitech/biblio/1043759
7. C. W. Hansen, "Parameter Estimation for Single Diode Models of Photovoltaic Modules", SAND2015-2065. https://www.osti.gov/servlets/purl/1177157
8. M. T. Boyd et al., "Evaluation and Validation of Equivalent Circuit Photovoltaic Solar Cell Performance Models". https://www.nist.gov/node/577671
9. Module datasheets: links in `reference/datasheet_modules.json`

Sources 1, 6, 7 and 8 were found through their catalogue pages or abstracts and not read in full. The equations were taken from source 2 and the pvlib 0.16.2 source code. pvlib notes that its Rsh follows effective irradiance (S*M) where the paper uses broadband irradiance; with M = 1 the two are identical.
