# SolarLab

Simulates a solar panel, breaks it on purpose, and finds what is wrong with a real one from its measured I-V curve.

![The diagnosis view with a measured curve of a shaded panel. Black dots are the measurement, the dashed line is the healthy panel, the solid line is the best explanation: shade on one cell.](docs/images/diagnosis.png)

*A real panel with partial shade. Dots: measured by M. Piliougine and G. Spagnuolo ([data](https://doi.org/10.5281/zenodo.4781151), CC BY 4.0). Lines: SolarLab.*

> **Status:** the software works and was tested on measurements that other groups published. My own measuring device does not exist yet; it is the next step.

**Stack:** Python · NumPy · SciPy · FastAPI · React · TypeScript · Plotly

## What it does

| View | What you can do there |
|---|---|
| **Simulator** | Turn datasheet values into I-V and P-V curves at any irradiance and cell temperature. Compare curves, sweep, export CSV |
| **Fault lab** | Add shade, a bad connection, leakage, dirt or a failed bypass diode. See the lost power, the second peak that fools a simple tracker, and the heat in a shaded cell |
| **Diagnosis** | Load a measured curve and get the most likely fault, its size with an uncertainty, and how sure the program is. Works with real sample curves, your own CSV file, or a virtual measurement |

![The fault lab with 60 % shade on one cell: the I-V curve has a step, the P-V curve has two peaks, and a simple tracker would stop at the lower one.](docs/images/fault-lab.png)

*The fault lab. A leaf that takes 60 % of the light from one of 54 cells costs 35 % of the power.*

## How well it works

Tested on real panels, measured outdoors by other research groups:

| Question | Result |
|---|---|
| Does it leave healthy panels alone? | 4 false alarms in 1,927 curves of 5 panels |
| Does it find a bad connection? | All 399 curves with a known resistor in series, at most 0.03 Ω off (mean of each day) |
| Does it find shade? | 340 of 341 curves |
| Does it see corrosion in a panel taken from a solar plant? | 0.60 Ω of extra resistance; a new panel gives 0.02 Ω |
| Can it predict the power of a new panel from its datasheet alone? | Within 2 % for 90 % of 669 readings in nine months |

Three thresholds of the diagnosis were set with some of the healthy, resistor and shade curves in view, so those rows are not a fully blind test. The last two are.

Full numbers, limits and sources: [field validation](docs/field-validation.md).

**On a simulated 20 W panel** it names a bad connection, leakage or shade in at least 98 % of the trials once the fault costs 5 % of the power. With 15 % dirt on top it still names nearly every fault that costs 10 %. Dirt alone needs a loss of 10 % and a good irradiance sensor. This [simulation study](docs/fault-study.md) also shows which parts of my device must be good.

**The equations themselves** agree with [pvlib](https://pvlib-python.readthedocs.io/) to about 13 digits ([validation report](docs/validation-report.md)). pvlib only checks the engine. It never runs in the program.

## How the diagnosis works

1. **Learn the healthy panel.** A few curves of the panel in good condition give its five parameters, its "fingerprint". The datasheet is the starting point.
2. **Try every explanation.** The panel model is fitted to the new curve once for each fault. Irradiance and temperature may shift a little, because sensors are never exact.
3. **Compare.** The best fit wins, but a fault with more unknowns has to fit clearly better. If the healthy panel explains the curve as well, the answer is "healthy". If nothing does, the answer is "unexplained".

Every answer can be checked by eye: the program draws its explanation through the measured points.

**Why no neural network?** I tried one. Trained only on simulations of the same panel, it named the faults in the measured curves just as well ([comparison](docs/network-comparison.md)). The physical method stays because it also says how large the fault is and how sure it is, and it needs no training for the next panel.

More: [fault model and diagnosis](docs/fault-model.md) · [the healthy panel](docs/mathematical-model.md) · [decisions](docs/decisions.md)

## Run it

You need Windows, Python 3.13+ and Node.js 24+.

```powershell
git clone https://github.com/Black-159/solar-panel-simulator.git
cd solar-panel-simulator
powershell -ExecutionPolicy Bypass -File start.ps1
```

The first run installs the packages and builds the interface. The app then opens at `http://127.0.0.1:8000`, with API docs at `/docs`. Press Ctrl+C to stop it.

## Your own measurements

One CSV file per sweep. The two comment lines and the header are optional; semicolons and a decimal comma work too.

```csv
# irradiance_w_m2 = 850
# t_cell_c = 47.5
voltage_v,current_a
0.41,8.052
0.96,8.049
```

## Tests

Run `start.ps1` once first, because it creates the virtual environment.

```powershell
cd backend
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
.venv\Scripts\python -m scripts.validate           # docs/validation-report.md, seconds
.venv\Scripts\python -m scripts.field_validation   # docs/field-validation.md, downloads 53 MB, about 15 minutes
.venv\Scripts\python -m scripts.fault_study        # docs/fault-study.md, about 20 minutes
```

`scripts.network_comparison` also needs scikit-learn, see the top of that file.

`npm test` in `frontend/` checks the CSV reader. GitHub runs all tests on every pull request.

## Project layout

| Folder | Contents |
|---|---|
| `backend/pv_engine/` | Panel model, faults, diagnosis. Needs only NumPy and SciPy |
| `backend/api/` | FastAPI layer |
| `backend/scripts/` | Write the reports in `docs/` |
| `frontend/` | React interface |
| `reference/` | Datasheet values, frozen pvlib results, sample curves of real panels |
| `docs/` | Equations, test results and decisions |

## Limits

- One fault at a time, with or without dirt on top. Two others at once usually end as "unexplained".
- Only a bad connection and shade were tested on real curves with a known answer. Leakage, dirt and a shorted bypass diode were tested by simulation.
- Crystalline silicon only. The input is cell temperature, not air temperature.
- Dirt on the panel and dirt on the irradiance sensor look the same.

## Next

The I-V tracer: a small device that sweeps a 10 to 20 W panel and sends the curve here.

## Türkçe özet

SolarLab, bir güneş panelinin akım-gerilim eğrisini veri sayfasından hesaplar, panele bilerek arıza ekler ve ölçülmüş bir eğriden arızanın ne olduğunu bulur. Gölge, kötü bağlantı, kaçak, kir ve bozuk baypas diyodunu ayırt eder; arızanın büyüklüğünü ve ne kadar emin olduğunu da söyler. Yöntem panelin fizik modeline dayanır; simülasyonla eğitilen küçük bir yapay sinir ağıyla da karşılaştırıldı. Başka üniversitelerin yayımladığı gerçek ölçümlerle sınandı. Sıradaki adım, küçük bir paneli ölçen kendi cihazım.

## Author

**Ali Alperen Çakır**, Electrical-Electronics Engineering, Çukurova University · [LinkedIn](https://linkedin.com/in/alialperencakir159)

## License

Code: [MIT](LICENSE). The sample curves in `reference/field_curves.json` belong to their authors and are used under CC BY 4.0; the file names them.
