# SolarLab: Solar Panel I-V Simulator

Computes the I-V and P-V curves of a solar panel from its datasheet values, at any irradiance and cell temperature. It is the reference model for an I-V characterization device I plan to build next.

![Left: KC200GT I-V curves from 200 to 1000 W/m². Right: P-V curves from 0 to 75 °C cell temperature. Dots mark the maximum power points.](docs/images/kc200gt-curves.png)

*Simulated curves of a Kyocera KC200GT (200 W). Dots mark the maximum power point.*

> **Status:** the simulator works. The device does not exist yet, so nothing here has been compared with my own measurements.

**Stack:** Python · NumPy · SciPy · FastAPI · React · TypeScript · Plotly

## What it does

- **Fits the single-diode model to a datasheet.** It finds the five parameters (photocurrent, saturation current, series and shunt resistance, ideality factor) from Isc, Voc, Vmp, Imp and the temperature coefficients.
- **Simulates other conditions** with the De Soto equations.
- **Shows the results in a web interface:** both curves, the maximum power point, fill factor and efficiency.
- **Warns when a result is outside the checked range** or rests on an assumption.

The engine uses only NumPy and SciPy. [pvlib](https://pvlib-python.readthedocs.io/) is used to check it, never to run it.

## Results

**Against pvlib:** 108 operating points on three modules (50 to 1000 W/m², 0 to 75 °C). The largest relative error is below 1e-13, so the equations are solved correctly. This does not show that the model matches a real panel.

**Against the datasheets:** the fit uses values at 1000 W/m² and 25 °C. The table compares it with the 800 W/m², 47 °C point, which the fit never saw.

| Module | Voc | Isc | Vmp | Imp | Pmax |
|---|---|---|---|---|---|
| KC200GT | −0.16 % | +0.10 % | +2.13 % | −0.56 % | +1.71 % |
| KC175GT | −0.01 % | +0.02 % | +1.58 % | −0.59 % | +1.13 % |
| KC50T | −0.17 % | +0.06 % | +2.28 % | −0.12 % | +2.42 % |

The model overestimates Vmp by about 2 % on all three modules. That error is reported, not tuned away.

Full numbers: [validation report](docs/validation-report.md)

## Three design choices

1. **The voltage temperature coefficient is part of the fit.** Isc, Voc, Vmp and Imp give four conditions for five unknowns. For the KC200GT, every ideality factor from 0.8 to 1.4 matches them. The Voc temperature coefficient is the fifth condition.
2. **The curve is drawn without solving an equation at each point.** Current appears on both sides of the single-diode equation. Using the diode voltage as the parameter makes both current and voltage explicit.
3. **The maximum power point is found where the slope is zero.** Power is almost flat at its peak, so searching for the highest value loses about half the digits.

Equations and reasoning: [mathematical model](docs/mathematical-model.md)

## Run it

You need Windows, Python 3.13+ and Node.js 24+.

```powershell
git clone https://github.com/Black-159/solar-panel-simulator.git
cd solar-panel-simulator
powershell -ExecutionPolicy Bypass -File start.ps1
```

The first run installs the packages and builds the interface. The app then opens at `http://127.0.0.1:8000`, with API docs at `/docs`. Press Ctrl+C to stop it.

## Tests

Run `start.ps1` once first, because it creates the virtual environment.

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m scripts.validate   # rewrites docs/validation-report.md
```

## Project layout

| Folder | Contents |
|---|---|
| `backend/pv_engine/` | Model, solver and parameter fit |
| `backend/api/` | FastAPI layer |
| `backend/tests/` | Tests |
| `frontend/` | React interface |
| `reference/` | Datasheet values and frozen pvlib results |
| `docs/` | Equations, validation and decisions |

## Limits

- Checked on three multicrystalline Kyocera modules only. The band gap values are for crystalline silicon.
- The input is cell temperature, not air temperature.
- One module under uniform light: no shading, bypass diodes or spectral effects.

## Next

1. Parameter sweeps, curve comparison and data export.
2. The I-V characterization device, and a comparison of its measurements with this model.

## Author

**Ali Alperen Çakır**, Electrical-Electronics Engineering, Çukurova University · [LinkedIn](https://linkedin.com/in/alialperencakir159)

## License

[MIT](LICENSE)
