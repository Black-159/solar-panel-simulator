You are acting as a senior electrical engineer, photovoltaic
systems engineer, numerical modeling specialist and full-stack
software engineer.

We are developing a Solar Panel I-V Characterization and
Simulation Platform.

Project location:
C:\dev\solar-panel-simulator

Create a new independent project. Do not modify any other
existing projects.

PROJECT CONTEXT

I am an Electrical and Electronics Engineering student developing
a physical Solar Panel I-V Characterization Device.

The hardware has not been developed yet.

The simulator will eventually serve as:

- A mathematical reference model for physical measurements.
- A photovoltaic engineering simulation platform.
- A testing environment for MPPT algorithms.
- A synthetic measurement data generator.
- A visualization and analysis interface for real hardware.
- A professional engineering portfolio project.

The application must be scientifically defensible, maintainable,
and suitable for future hardware integration.

Avoid unnecessary complexity and premature abstractions.

==================================================
PHASE 1 — RESEARCH AND ARCHITECTURE
==================================================

Before implementation, investigate established photovoltaic
modeling techniques and reliable engineering references.

Prioritize:

- Single-diode photovoltaic model
- De Soto five-parameter model
- NREL photovoltaic modeling resources
- Sandia PV Performance Modeling Collaborative
- pvlib documentation
- Manufacturer datasheets

Document:

- Mathematical equations
- Parameter definitions
- Units
- Assumptions
- Numerical limitations
- Valid operating ranges
- Reference sources

Do not invent physical constants, manufacturer specifications
or validation results.

Create:

docs/architecture.md
docs/mathematical-model.md
docs/references.md
docs/roadmap.md

==================================================
PHASE 2 — TECHNOLOGY STACK
==================================================

Preferred backend:

- Python
- FastAPI
- NumPy
- SciPy
- Pydantic
- pvlib for reference and validation
- Pytest
- Ruff

Preferred frontend:

- React
- TypeScript
- Vite
- Tailwind CSS
- Plotly.js or another suitable scientific charting library

The simulation engine must be independent from the API
and frontend.

The application should run locally on Windows.

Use an isolated virtual environment.
Do not require Docker, authentication, cloud services,
external AI APIs or a database for the initial version.

Provide simple startup scripts and installation instructions.

==================================================
PHASE 3 — PHOTOVOLTAIC SIMULATION ENGINE
==================================================

Implement a physically meaningful single-diode model.

Use the governing equation:

I = Iph
    - I0 * [exp((V + I*Rs)/(n*Ns*Vt)) - 1]
    - (V + I*Rs)/Rsh

Where:

Iph = Photocurrent
I0 = Diode saturation current
Rs = Series resistance
Rsh = Shunt resistance
n = Diode ideality factor
Ns = Number of series-connected cells
Vt = kT/q

Clearly distinguish between cell-level and module-level
parameters.

Implement:

- Temperature-dependent photocurrent
- Temperature-dependent saturation current
- Irradiance-dependent behavior
- Series resistance effects
- Shunt resistance effects
- Thermal voltage calculation
- Standard Test Conditions
- Robust numerical root solving
- Numerical convergence handling
- Input validation
- Physically meaningful boundary conditions

Support:

- STC irradiance of 1000 W/m²
- STC cell temperature of 25°C
- Configurable irradiance
- Configurable cell temperature

Do not confuse ambient temperature with cell temperature.

Calculate:

- Open-circuit voltage (Voc)
- Short-circuit current (Isc)
- Maximum power point voltage (Vmp)
- Maximum power point current (Imp)
- Maximum power (Pmax)
- Fill factor (FF)
- Conversion efficiency when panel area is available
- I-V curve
- P-V curve

Use numerical optimization to determine the maximum power
point accurately rather than relying exclusively on a
coarse sampled curve.

Handle zero irradiance and invalid parameter combinations
without producing misleading results.

==================================================
PHASE 4 — PANEL CONFIGURATION
==================================================

Support two input modes.

MODE A — Datasheet mode

- Panel name
- Manufacturer
- Voc
- Isc
- Vmp
- Imp
- Number of cells
- Temperature coefficients
- Panel area
- Additional required fitting parameters

Implement a documented parameter estimation method.

Do not assume that four datasheet values uniquely determine
all five single-diode model parameters.

Report fitting residuals, convergence status and limitations.

MODE B — Advanced engineering mode

Allow direct editing of:

- Photocurrent
- Saturation current
- Series resistance
- Shunt resistance
- Ideality factor
- Cell count
- Relevant reference conditions

Include at least three verified example modules from a
reliable source where available.

Clearly label synthetic examples if real specifications
cannot be verified.

Allow custom panel profiles to be saved locally and
imported/exported as JSON.

==================================================
PHASE 5 — PROFESSIONAL USER INTERFACE
==================================================

Create a modern scientific engineering dashboard.

The visual quality should resemble professional engineering
software such as MATLAB applications, laboratory measurement
software or modern photovoltaic analysis tools.

Avoid generic AI-generated landing pages, excessive gradients,
unnecessary animations and decorative components.

The simulator must be immediately usable when opened.

Layout:

LEFT PANEL
- Panel selection
- Electrical parameters
- Irradiance slider and numeric input
- Cell temperature slider and numeric input
- Simulation configuration
- Reset to STC
- Save configuration

MAIN WORKSPACE
- Large interactive I-V graph
- Large interactive P-V graph
- Maximum power point marker
- Voc and Isc markers
- Zoom and pan
- Interactive crosshair
- Hover values with correct engineering units
- Curve legend
- Export graph as PNG or SVG

RESULTS PANEL
- Voc
- Isc
- Vmp
- Imp
- Pmax
- Fill factor
- Efficiency
- Numerical solver status

Additional requirements:

- Recalculate curves when parameters change.
- Support multiple curves on the same graph.
- Allow users to freeze a curve and compare it
  with subsequent simulations.
- Include light and dark themes.
- Use consistent engineering notation.
- Support English and Turkish where practical.
- Prioritize desktop engineering workflows.
- Make the interface responsive.

==================================================
PHASE 6 — PARAMETER SWEEP AND COMPARISON
==================================================

Implement configurable parameter sweeps.

Examples:

Irradiance:
200, 400, 600, 800, 1000 W/m²

Temperature:
0, 15, 25, 40, 60, 75°C

Allow comparison of:

- Different irradiance values
- Different cell temperatures
- Different panel models
- Different series resistance values
- Different shunt resistance values

Visualize how these parameters affect:

- Voc
- Isc
- Pmax
- Fill factor
- Efficiency

Provide downloadable comparison tables.

==================================================
PHASE 7 — DATA EXPORT AND MEASUREMENT IMPORT
==================================================

Implement:

- CSV export
- JSON export
- Graph export
- Simulation metadata export
- CSV measurement import

For imported measurement data:

- Overlay measured and simulated I-V curves.
- Overlay measured and simulated P-V curves.
- Calculate absolute error.
- Calculate MAE.
- Calculate RMSE.
- Calculate relative error where mathematically valid.
- Compare measured and simulated maximum power points.

Handle different voltage sampling intervals correctly
through documented interpolation.

Do not extrapolate outside valid measurement ranges
without explicit indication.

Include a synthetic measurement generator with configurable:

- Voltage measurement noise
- Current measurement noise
- Sensor offset
- Gain error
- Sampling resolution
- ADC quantization

Clearly distinguish synthetic measurements from real
laboratory measurements.

Never present synthetic measurements as experimental
validation.

==================================================
PHASE 8 — FUTURE HARDWARE INTEGRATION
==================================================

Design a clean and minimal measurement interface suitable
for future integration with:

- ESP32
- Arduino
- STM32
- USB serial communication
- External voltage and current measurement circuits
- Electronic load systems
- Temperature sensors
- Irradiance sensors

Define a measurement data contract containing:

- Timestamp
- Voltage
- Current
- Power
- Cell temperature
- Irradiance
- Measurement source
- Optional device identifier

Implement a mock measurement source that conforms to
this interface.

Do not implement actual hardware control yet.

Document the future hardware integration architecture,
data flow and calibration requirements.

Do not assume that the hardware has already been selected.

==================================================
PHASE 9 — SCIENTIFIC VALIDATION
==================================================

This is a critical requirement.

Implement automated tests covering:

- STC calculations
- Zero irradiance
- Open-circuit conditions
- Short-circuit conditions
- Maximum power point calculation
- Fill factor calculations
- Temperature variation
- Irradiance variation
- Series resistance variation
- Shunt resistance variation
- Invalid input handling
- Numerical convergence
- Parameter fitting
- CSV import/export
- API responses

Compare the independently implemented model against pvlib
using identical model parameters and operating conditions.

Where reference data is available, compare against
manufacturer datasheets.

Record:

- Expected values
- Actual values
- Absolute errors
- Relative errors
- Acceptance tolerances
- Explanations for discrepancies

Justify all numerical tolerances.

Create:

docs/validation-report.md

Do not weaken tests or modify expected values merely
to obtain successful results.

Explicitly distinguish numerical verification,
datasheet agreement and experimental validation.

==================================================
PHASE 10 — ADVANCED FEATURES
==================================================

Only start these features after the core simulation,
interface, export and validation functionality works.

- Series-connected PV modules
- Parallel-connected PV modules
- Bypass diode modeling
- Partial shading
- Multiple local maximum power points
- Global maximum power point identification
- Perturb and Observe MPPT
- Incremental Conductance MPPT
- Dynamic irradiance scenarios
- MPPT tracking efficiency comparison

For MPPT simulations, document the assumed converter,
sampling interval, operating-point dynamics and limitations.

Do not represent static curve optimization as a complete
dynamic MPPT simulation.

If these features cannot be implemented and validated
properly within the available time, document them as
future work instead of creating misleading placeholders.

==================================================
PHASE 11 — DOCUMENTATION AND DELIVERY
==================================================

Create a professional GitHub-ready repository.

Include:

README.md
docs/architecture.md
docs/mathematical-model.md
docs/validation-report.md
docs/hardware-integration.md
docs/references.md
docs/roadmap.md
docs/user-guide.md
CHANGELOG.md
PROGRESS.md

README should include:

- Project purpose
- Features
- Architecture
- Actual application screenshots
- Installation instructions
- Usage examples
- Mathematical background
- Validation results
- Known limitations
- Future development plans

Use English for source code and technical documentation.
Provide a Turkish user guide and Turkish final report.

==================================================
EXECUTION RULES
==================================================

- Work autonomously within the new project directory.
- Do not stop after producing a plan.
- Implement the actual working application.
- Do not modify unrelated projects.
- Do not access AI Sales Assistant or its backups.
- Do not install packages globally.
- Do not use paid APIs.
- Do not create external accounts.
- Do not push to GitHub.
- Do not modify system-wide settings.
- Never fabricate test results or scientific references.
- Maintain PROGRESS.md throughout development.
- Update PROGRESS.md after each completed phase.
- Record unresolved issues and next actions.
- Run backend tests, frontend build and lint checks.
- Launch the application locally and verify the
  primary user workflows.
- Inspect the rendered interface and fix visual defects.
- Verify that frontend and backend actually communicate.
- Verify that the application can be started again
  using the documented instructions.

Prioritize engineering correctness and a working vertical
slice before expanding the feature set.

Development priority:

P0 — Mathematical engine, validation and working UI.
P1 — Parameter sweeps, comparison and data export.
P2 — Measurement import and mock hardware interface.
P3 — Arrays, partial shading and MPPT.

If the context window or usage limit approaches exhaustion,
save all current progress and create CONTINUE.md containing
the exact instructions required to resume development.

At the end, provide a Turkish delivery report containing:

1. What was implemented.
2. What was actually tested.
3. Numerical validation results.
4. Remaining limitations.
5. How to start the application.
6. Recommended next development steps.

Begin now.
