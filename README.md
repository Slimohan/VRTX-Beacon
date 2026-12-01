# VRTX-Beacon

The [Beacon macros](https://github.com/Slimohan/klipper-beacon-macros) on a tool changer that runs [VRTX](https://github.com/Slimohan/VRTX). It is a thin layer: nothing in the Beacon macros or in VRTX is edited, so the same Beacon macros keep working on a single-tool printer.

## What it does

- **Contact work uses one tool.** The true zero, the Beacon calibration and the compensation mesh measure the nozzle that touches the bed, and the offsets of all other tools are measured against the reference tool. The `VRTX_BEACON_*` commands mount the reference tool first (T0 unless you change it), then run the Beacon command with the same parameters.
- **Print start for several tools.** `VRTX_BEACON_START_PRINT` is `START_PRINT` plus `INITIAL_TOOL=<n>`. The preheat and heat soak use the reference tool's heater, the leveling and the true zero run with the reference tool mounted, the bed mesh runs as usual (proximity, any tool), then the tool the print starts with is mounted and its heater is waited for.
- **The thermal expansion offset follows the mounted tool.** After every tool change the Beacon macros are pointed at the new tool's heater and the offset is brought to its temperature. This uses the `VRTX_USER_AFTER_T` hook of VRTX, because the toolchanger puts the G-code offsets back at the end of a change and would undo anything set in `after_change_gcode`.

## Install

You need a VRTX that has `VRTX_USER_AFTER_T` (VRTX pull request 41; `git pull` in `~/VRTX` once it is merged), the Beacon macros with `beacon_print.cfg` and, if you want the expansion offset to follow every temperature change, `beacon_heater_hooks.cfg`.

```
cd ~/printer_YOUR_PRINTER_NAME_data/config
git clone https://github.com/Slimohan/VRTX-Beacon.git vrtx_beacon
```

In `printer.cfg`, this file goes **last**, after the Beacon macros and after VRTX:

```
[include beacon_macros/beacon_macros.cfg]
[include beacon_macros/beacon_heater_hooks.cfg]
[include beacon_macros/beacon_print.cfg]
[include VRTX/vrtx.cfg]
[include vrtx_beacon/vrtx_beacon.cfg]
```

Restart, then run `VRTX_BEACON_CHECK`. It moves nothing and tells you what is not wired.

It redefines `_USER_START_PRINT_BEFORE_HOMING`, `_USER_START_PRINT_AFTER_HEATING_BED`, `_USER_START_PRINT_PARK`, `_USER_END_PRINT_PARK` and `VRTX_USER_AFTER_T`. If you had your own steps in those, put them in `_VRTX_BEACON_USER_BEFORE_HOMING`, `_VRTX_BEACON_USER_AFTER_HEATING_BED`, `_VRTX_BEACON_USER_PARK`, `_VRTX_BEACON_USER_END_PRINT_PARK` or `_VRTX_BEACON_USER_AFTER_T` (empty macros, redefine them in your own config after the include). They get the same parameters.

## Slicer start G-code

Replace `START_PRINT` with `VRTX_BEACON_START_PRINT` and add the tool the print starts with. In OrcaSlicer the placeholder for the first tool is `initial_tool` (check it in an exported G-code file):

```
VRTX_BEACON_START_PRINT EXTRUDER_TEMP=[nozzle_temperature_initial_layer] EXTRUDER_OTHER_LAYER_TEMP=[nozzle_temperature] BED_TEMP=[bed_temperature_initial_layer_single] INITIAL_TOOL=[initial_tool]
```

Keep the other parameters your Beacon macros use (`FIRST_X`, `FIRST_Y`, chamber temperatures...). A plain `START_PRINT` is refused on purpose, so a print cannot start without the tool handling.

## First calibration

The Beacon data from before the conversion belongs to the old carriage. With T0 as the reference tool:

```
VRTX_BEACON_CHECK
BEACON_PREFLIGHT_CHECK
VRTX_BEACON_FULL_CALIBRATE
```

Then run the VRTX offset calibration (`VRTX_CALIBRATE`) again and save, so the tool offsets are measured against the new Beacon zero.

## Commands

All take the parameters of the Beacon command of the same name: `VRTX_BEACON_FULL_CALIBRATE`, `_INITIAL_CALIBRATION`, `_FINAL_CALIBRATION`, `_POKE_TEST`, `_CALIBRATE_NOZZLE_TEMP_OFFSET`, `_MEASURE_BEACON_OFFSET`, `_TRUE_ZERO`, `_PROBE_CLEAN`, `_CREATE_SCAN_COMPENSATION_MESH`.

Settings are `_VRTX_BEACON_SETTINGS`: `variable_reference_tool: -1` (-1 = the reference tool of VRTX). Put an override in `printer.cfg` after the include.

## Known limits

- The reference tool is left at its temperature in its dock when the print starts with another tool; VRTX's own standby handling decides what happens to it.
- The expansion offset is as good as `nozzle_expansion_coefficient` of the reference tool; identical hotends expand equally, so one value serves all tools.
- Beacon X/Y offsets are for the carriage, not a tool, so they do not change with the tool.

## Tests

```
tests/render_check.py
tests/klipper_check.py --klipper ~/klipper --toolchanger ~/klipper-toolchanger --vrtx ~/VRTX --beacon ~/klipper-beacon-macros
```

The first needs only Jinja2, the second a Linux-host Klipper build (see VRTX's tests).

GPL-3.0.

## Empty carriage after every print

`END_PRINT` (which `CANCEL_PRINT` also runs) puts the mounted tool back in its dock, after the filament retract and the Z lift and before the park, so the next print starts with an empty carriage. Set `variable_drop_at_end: 0` in `_VRTX_BEACON_SETTINGS` to keep the tool mounted.

It never stops the end of the print: if the toolchanger is in an error state or the printer is not homed, the tool stays and the console says so; run `VRTX_DROP_TOOL` once that is fixed. A print that fails with an error ends the same way as a cancelled one, when you cancel it. An emergency stop (`M112`) runs no macros at all, so the tool stays there until you restart and run `VRTX_DROP_TOOL`. `CANCEL_PRINT` has to be the one from `beacon_cancel_print.cfg` (or another that calls `END_PRINT`).
