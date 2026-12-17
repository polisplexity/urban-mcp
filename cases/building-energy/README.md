# How does a weekday lighting change affect office energy use?

A municipal facilities analyst can compare four lighting schedules in the same Chicago small office reference building. The solver recalculates electricity and gas for all 8,760 hours. The example tests a mechanism: less lighting reduces internal heat gains, so the model can require more heating even as electricity use falls.

**This is a simulated reference building.** It does not describe a municipal property, measure actual consumption, predict utility bills or establish that a lower lighting level meets an illumination requirement.

## Results and limitations

| Weekday lighting level | Annual electricity (kWh) | Annual gas input (kWh) | Highest hourly mean electric load (kW) | Native warnings |
| ---: | ---: | ---: | ---: | ---: |
| 90% reference | 65,697.73 | 22,408.80 | 19.70 | 352 |
| 75% | 63,672.52 | 23,001.50 | 18.69 | 315 |
| 60% | 61,650.68 | 23,610.95 | 17.69 | 343 |
| 45% | 59,631.66 | 24,235.26 | 16.68 | 349 |

At 60%, the simulated annual difference from 90% is **4,047.05 kWh less electricity and 1,202.14 kWh more gas input**. Lighting electricity falls by 3,742.24 kWh. Cooling electricity also changes. The lighting and other end-use meters are part of the facility totals. Do not add them again. The demand value is an hour's average, distinct from a short-interval billing peak.

All four runs returned exit code zero with successful end markers and zero severe errors. The upstream model still produces repeated warnings about low outdoor temperatures during cooling and possible coil frost, pump power or efficiency, an unavailable interior equipment gas meter and invalid monthly report variables. The seven chosen hourly meters are complete. The missing gas end use is excluded. The warnings constrain physical interpretation. They have not been corrected by tuning parameters.

## Run the case

Use Docker Compose with additional build contexts, Linux AMD64 and Python 3.12. From the repository root:

```sh
python -m urban_mcp_office.acquire
docker compose -f cases/building-energy/compose.yaml build office
docker compose -f cases/building-energy/compose.yaml run --rm --no-deps -T office native
docker compose -f cases/building-energy/compose.yaml run --rm --no-deps -T office test
docker compose -f cases/building-energy/compose.yaml run --rm --no-deps -T office serve
```

The first command stages the verified 240,239,507-byte upstream distribution under `.urban-mcp/energyplus-25.2.0`. To supply an existing download instead, use `python -m urban_mcp_office.acquire --from-file /path/to/archive.tar.gz`. A changed archive fails verification. The build uses the pinned [Python SDK dependencies](../../adapters/land_use/runtime.lock.txt) and the distribution's native CLI. The initial slim image lacked libX11.so.6. Installing the Debian runtime package libx11-6 fixed startup. The package is resolved at build time.

Use the last command as the host's stdio process with an absolute Compose path. The built server needs no network, credentials or operator mounts. It runs as a non-root user with a read-only root, two CPUs, 1 GiB memory and temporary per-run directories. Allow time for up to two annual runs on the first comparison. Each native process has a 120-second timeout. The server serialises runs and caches at most four profiles for its lifetime. User requests cannot supply paths, weather, model code or command arguments.

## Function matrix

| Read-only tool | Arguments | Answer |
| --- | --- | --- |
| `office_energy_profile` | `{"weekday_percent":90}` | Annual and monthly energy for seven meters with monthly peaks |
| `compare_office_lighting` | `{"weekday_percent":60}` | Annual reference, scenario, signed differences and separately selected demand peaks |
| `office_peak_day` | `{"month":7,"weekday_percent":60}` | The first day reaching that month's highest hourly mean electricity demand, with 24 hourly rows |

The percentage is an integer in 45, 60, 75 or 90. It is the fraction of installed lighting power in use during the selected period. The reference is 90%. Month ranges from 1 to 12. The peak day may change between scenarios. Keep each scenario's date and hour when comparing profiles.

## Source contract and transformations

The [DOE commercial reference building collection](https://www.energy.gov/cmei/buildings/new-construction-commercial-reference-buildings) provides context. The exact files come from the [EnergyPlus version 25.2.0 release](https://github.com/NatLabRockies/EnergyPlus/releases/tag/v25.2.0), accessed 17 December 2026. Use the [upstream license and naming conditions](https://github.com/NatLabRockies/EnergyPlus/blob/v25.2.0/LICENSE.txt). The local build retains the upstream license and Python notice. The repository contains original interface code and numerical receipts. The archive, example IDF, weather, binaries and modified models remain outside Git. The repository license does not grant redistribution rights for them.

| Asset | SHA-256 |
| --- | --- |
| [Ubuntu 22.04 x86-64 archive](https://github.com/NatLabRockies/EnergyPlus/releases/download/v25.2.0/EnergyPlus-25.2.0-cf7368216c-Linux-Ubuntu22.04-x86_64.tar.gz) | `e454fecd0f40be2e7ad8b574722b58ef8b9adc15aadfa31716f1c70a93ced4da` |
| `ExampleFiles/RefBldgSmallOfficeNew2004_Chicago.idf` | `335a1739b7e08748f7aa75900f43c2183d4649ab667cd6dda780275297fcc33d` |
| `WeatherData/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.epw` | `3cc3dc0c7bcc93e7203e8d9aab657d384315f5a0c86cdede23f792d437a0309f` |

- **Geometry and plant.** The model represents approximately 511 m² on one floor, a core and four perimeter zones plus an attic. It uses the new-construction 90.1-2004 reference assumptions. Retain its windows, envelope, packaged systems, sizing, people, equipment, ventilation, infiltration and thermostats. No parcel coordinates or spatial join are involved.
- **Weather.** Chicago O'Hare TMY3, station 725300, 41.98° N, 87.92° W, elevation 201 m. Use the weather file's site for the annual environment. The file represents a typical year. The solver's 2017 calendar labels do not establish observations from that year.
- **Lighting.** Five lighting objects use 10.76 W/m² and `BLDG_LIGHT_SCH`. After verifying the IDF, change only the unique weekday schedule fraction from 08:00 through 17:00. Keep weekends, holidays and sizing-day values. The native output uses end-of-hour labels 1 to 24. The affected labels are 9 to 17 in standard time and 8 to 16 with the daylight-saving indicator. Each alternative changes exactly 2,268 hourly lighting values. Equipment electricity stays identical.
- **Simulation.** The example defaults to sizing periods only. Use the original [command-line interface](https://github.com/NatLabRockies/EnergyPlus/blob/v25.2.0/doc/running-energyplus-from-command-line.md) with `--annual`, the supplied EPW and six zone timesteps per hour. Require a successful return and end marker. Read the native [meter output](https://bigladdersoftware.com/epx/docs/25-2/output-details-and-examples/index.html), check a single annual environment and all ordered hours, then divide summed joules by 3,600,000. Reconcile hourly facility sums to native monthly meters before reporting.

## Existing bindings and fit

| Candidate | Role and decision |
| --- | --- |
| [LBNL EnergyPlus MCP](https://github.com/LBNL-ETA/EnergyPlus-MCP) | Offers IDF loading, model inspection and simulation. A general model session would still need an exact edit contract, fixed weather, native warning retention and checks on every hourly meter |
| [EnergyPlus MCP for epJSON](https://github.com/ericmartinpe/EnergyPlus-MCP-epjson) | An alternative for epJSON workflows. The released reference is an IDF. A format conversion would add another transformation to verify |
| [OpenStudio](https://github.com/NatLabRockies/OpenStudio) and [City Energy Analyst](https://github.com/architecture-building-systems/CityEnergyAnalyst) | Model authoring and district analysis are useful at broader scales. This case has one existing model and no municipal building stock or district system inputs |

Only the upstream solver CLI is exercised. The Python MCP SDK exposes the fixed experiment. No candidate server code is copied or qualified. The [registry](../../registry/tools.json) does not resolve licensing for the two candidate MCP servers. Review their terms before adoption.

## Verification and transfer

The [stdio receipt](evidence/stdio.json) covers four annual native simulations and four separate server runs, 48 peak-day profiles, 64 calls including seven expected errors, and recovery. [Synthetic tests](../../tests/test_office.py) reject changed inputs, missing or duplicated readings, mismatched units or intervals and unsupported requests. CI allows 0.1 kWh per annual meter and 0.01 kW at the same peak time across machines. It reports warning counts for review.

A [second local check](evidence/cross-check.json) compared the original CLI's hourly meter file with 245,280 SQLite values across the four cases. Another stdio client matched 8,428 annual, monthly and peak-day values against SQLite within 0.00011 kWh. The SQLite integrity checks passed, yet both completion flags in the Simulations table read FALSE in all four databases. This discrepancy remains unresolved. The interface uses the exit status, native end marker and reconciled meter records. The recorded meter file hashes include run timestamps and are trace identifiers only.

For a specific property, obtain authorised dimensions, orientation, zoning, materials, glazing, shading, installed lighting, controls, HVAC and commissioning data. Verify occupancy, local working days, actual weather and time conventions. Compare end uses and bills with measured loads and review comfort, illuminance and equipment warnings before considering operational changes. No site calibration, blind host evaluation or [independent qualification](../../docs/product-qualification.md) is claimed.
