# Faults and diagnosis

How `pv_engine` simulates a panel with a fault, and how it finds the fault from a measured curve.
The healthy panel is described in [mathematical-model.md](mathematical-model.md), the tests on real
panels in [field-validation.md](field-validation.md).

## 1. A panel with a fault (`faults.py`)

The one-diode equation treats the module as one big diode. That stops working once the cells differ,
for example when a leaf covers one of them. So here the module is a string of cells. The current is
the same in every cell of a string, which makes it the natural parameter: choose a current, find the
voltage of each cell, add them up.

**A cell** has the module parameters divided by the number of cells in series, $N_s$:

$$I = I_L - I_0\left(e^{V_d/a_c} - 1\right) - V_d\,G_c, \qquad V = V_d - I\,\frac{R_s}{N_s}, \qquad a_c = \frac{a}{N_s}, \quad G_c = \frac{N_s}{R_{sh}}$$

For a given $I$ this is solved for $V_d$ with Newton's method. $I(V_d)$ falls and is concave, so
Newton started to the right of the solution walks onto it and cannot jump past it.

**A shaded cell** gets less light, so its $I_L$ is smaller. If the string current is higher than that,
the other cells push it into reverse voltage. It then turns their power into heat. In this range it
only leaks, by 0.66 % of the photocurrent per volt. This number is close to the median of the measured
curves in [section 4 there](field-validation.md); real cells differ from each other by a factor of two or so.

**A bypass diode** sits across each group of cells. It conducts when the group voltage falls to
−0.5 V, and holds it there:

$$V = \sum_{\text{groups}} \max\left(V_{\text{group}}(I),\ -0.5\ \text{V}\right)$$

This makes the step in the curve of a shaded panel, and a second peak in its P-V curve.

**The other faults** act on the whole module:

| Fault | In the model | What it does to the curve |
|---|---|---|
| Bad connection | $V \to V - I\,R_{\text{extra}}$ | the steep right side leans to the left |
| Leakage | $I \to I - V/R_{\text{leak}}$ | the flat top slopes down |
| Dirt | less irradiance on every cell | the curve moves down and keeps its shape |
| Shorted bypass diode | the group adds 0 V | the curve is cut off on the right |
| Shade, broken cell | smaller $I_L$ in some cells | a step |

These are the shapes that IEC 62446-1 (Annex D) tells a technician to look for: a step, low current,
low voltage, a slope of the horizontal part, a slope of the vertical part. (It also lists a rounder
bend, which is not a separate fault here.)

Every local power maximum is found as a root of $dP/dI$, not by picking the largest sample. Two results
matter in practice: the first peak next to Voc, where a simple tracker stops, and the heat in the
shaded cell, $|V|\,I$, which grows until the bypass diode takes over.

Checked against pvlib: 8 shaded cases, every cell solved separately
(`reference/generate_shading_reference.py`). Without a fault the result equals the simulator.

## 2. A measured curve (`measurement.py`)

A tracer puts most of its samples where the load moves slowly. Without a correction those parts would
dominate every fit. $V/V_{oc} - I/I_{sc}$ grows steadily along the curve, so the samples are averaged in
60 equal steps of it. The flat part, the bend and the steep part then count alike.

Voc, Isc and Pmax are also read from the points alone, without a model. Pmax comes from a fourth-order
polynomial around the maximum, as in ASTM E1036, because the largest single V·I would count noise as
power. Next to a kink no polynomial fits, and the largest sample is used.

## 3. The fingerprint of a healthy panel (`fingerprint.py`)

A datasheet describes a product, not the panel on the bench. Its power may differ by 3 %, and the cables
of the tracer add resistance. Both look like faults. So the five parameters are fitted once to a few
curves of the panel while it is known to be healthy, at different irradiance if possible.

- Irradiance and temperature readings have errors. Each curve gets two small corrections, and the fit
  pays for them in proportion to the error of the sensor.
- Without an irradiance reading, the panel is its own light sensor: Isc sets the scale.
- $V_{oc}$ is fitted instead of $I_0$. $I_0$ and $n$ move together over many decades, $V_{oc}$ and $n$ do not.
- $\alpha_{sc}$ and the number of cells cannot be seen in the curves. They come from the datasheet.

## 4. The diagnosis (`diagnosis.py`)

Every fault above is one version of the panel with one unknown size (two for shade: depth, and how much
the shaded cell leaks). All of them are fitted to the same points, together with the two corrections for
irradiance and temperature. Then they are compared:

$$\text{score} = \chi^2 + k\,\ln(12), \qquad \chi^2 = \frac{12}{N}\sum_{j=1}^{N}\left(\frac{I_{\text{model},j} - I_j}{\sigma_j}\right)^2 + \text{cost of the corrections}$$

| Symbol | Meaning |
|---|---|
| $\sigma_j$ | expected error of a point: 0.4 % of Isc, and 0.1 % of Voc turned into a current along the slope. A healthy panel misses the one-diode model by about this much |
| $N$ | points after averaging, up to 60 |
| 12 | neighbouring points share the same error, so a curve holds fewer independent facts than points |
| cost of the corrections | how many sigma the irradiance and temperature readings had to move, squared; for shade also the leakage of the cell |
| $k$ | unknowns of the fault. A fault with more unknowns fits better by itself and must pay for that |

The rules:

1. A fault that costs less than 2 % of the power is not reported. Every fault can be made so small that
   it improves the fit a little.
2. A fault must score at least 4 better than the healthy panel. The lead over the next explanation gives
   the confidence: above 10 high, above 4 medium, otherwise low.
3. If the best single fault leaves a visible misfit, or needs the irradiance sensor to read more than 2
   sigma too high, each fault is tried again on a dirty panel, because outdoors many panels are dirty.
   That is one unknown more, so it must score at least 4 better than every single fault, and the fault
   itself must still cost 2 %.
4. If even the best explanation misses the points by more than 3 times the expected error, the answer
   is "unexplained". The light may have changed during the sweep, or there are two other faults.

The size of a fault comes with a ± of one sigma. It covers noise and sensor errors, and assumes that the
explanation itself is right. With two shaded cells instead of one, for example, the depth comes out
slightly off, and the ± does not show that.

### What it cannot tell apart

- **Dirt and a dirty sensor.** Both say: less current than expected. Without an irradiance reading, dirt
  cannot be seen at all, and the program says so.
- **Shade and a broken cell.** Both leave a cell with less current.
- **Shaded groups at low light.** The step gets small, and the number of groups becomes uncertain.
- **Two faults at once**, unless one of them is dirt.

## 5. A virtual tracer (`instrument.py`)

`measure()` returns what a real device would report: 60 points, noise, gain errors, limited resolution, a
load that cannot reach 0 V, and errors in irradiance and temperature.
[fault-study.md](fault-study.md) uses it to ask how good the parts of the real device must be.

## Limits

- Breakdown of a cell in reverse is not modelled. Above 15 V the program warns.
- All shaded cells lose the same share of light, and all cells have the same temperature.
- The diagnosis was tested on real curves for a bad connection and for shade. Leakage, dirt and shorted
  groups were tested by simulation only.

## Sources

- W. De Soto, S. A. Klein, W. A. Beckman (2006), Improvement and validation of a model for photovoltaic
  array performance, Solar Energy 80. The healthy panel; see `docs/handoff.md`.
- IEC 62446-1, Annex D: how to read the shape of a measured I-V curve.
- ASTM E1036: Pmax from a polynomial through the points around it.
- Z. Yang, Y. Li, J. Zhang, Y. Liu, K. Ding (2025), Fault diagnosis and quantification for photovoltaic
  arrays based on differentiable physical models, [arXiv:2512.17107](https://arxiv.org/abs/2512.17107):
  the same idea, a physical model with reverse-biased cells and bypass diodes fitted to the curve.
- Neural networks trained on simulated curves: the
  [review by Wang, Su and Hou (2026)](https://doi.org/10.3389/feart.2026.1949465), Table 3, lists one with
  99.9 % accuracy in training and 78 % on 23 field samples (Lin et al., 2024). In
  [our own comparison](network-comparison.md) a small network trained on simulations of the very panel did
  not lose accuracy on measured curves. SolarLab uses the physical method because it also gives the size
  of the fault, an uncertainty and an honest "unexplained".
