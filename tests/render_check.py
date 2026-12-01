#!/usr/bin/env python3
"""Renders the VRTX-Beacon macros with a made-up printer state and checks the G-code.
No Klipper needed, only Jinja2.

    tests/render_check.py

Same idea as the render check of VRTX: Klipper builds a macro with Jinja2 and the
delimiters {% %} and { }, this does the same with a stand-in `printer` object.
"""
import os
import re
import sys

import jinja2

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = os.path.join(REPO, "vrtx_beacon.cfg")


class D(dict):
    def __getattr__(self, k):
        try:
            return self[k]
        except KeyError:
            raise AttributeError(k)


def d(**kw):
    return D(kw)


def load_macros(path):
    macros = {}
    for sec in re.split(r"(?m)^\[", open(path).read())[1:]:
        head, _, body = sec.partition("]\n")
        kind, _, name = head.partition(" ")
        if kind != "gcode_macro":
            continue
        m = re.search(r"(?m)^gcode:\s*\n((?:[ \t]+.*\n|[ \t]*\n)*)", body)
        lines = [l for l in (m.group(1).split("\n") if m else []) if not l.strip().startswith("#")]
        macros[name.strip()] = "\n".join(lines)
    return macros


MACROS = load_macros(CFG)


class Raise(Exception):
    pass


def render(name, printer, **params):
    echo = []
    env = jinja2.Environment("{%", "%}", "{", "}")
    env.globals["action_respond_info"] = lambda m: echo.append(m) or ""

    def boom(m):
        raise Raise(m)

    env.globals["action_raise_error"] = boom
    out = env.from_string(MACROS[name]).render(
        printer=printer, params=d(**params),
        rawparams=" ".join("%s=%s" % kv for kv in params.items()))
    return [l.strip() for l in out.split("\n") if l.strip()], echo


def state(tool=0, status="ready", **over):
    p = d(
        toolchanger=d(tool_number=tool, status=status, tool_numbers=[0, 1, 2],
                      tool_names=["tool T0", "tool T1", "tool T2"]),
        beacon=d(),
        configfile=d(config=d()),
    )
    for n in range(3):
        p["tool T%d" % n] = d(extruder="extruder" if n == 0 else "extruder%d" % n)
    p["gcode_macro _VRTX_BEACON_SETTINGS"] = d(reference_tool=-1, drop_at_end=1)
    p["toolhead"] = d(homed_axes="xyz")
    p["gcode_macro _VRTX_BEACON_STATE"] = d(armed=0)
    p["gcode_macro _VRTX_SETTINGS"] = d(reference_tool=0)
    p["gcode_macro _BEACON_SETTINGS"] = d()
    p["gcode_macro START_PRINT"] = d()
    p["gcode_macro _BEACON_UPDATE_NOZZLE_TEMP_OFFSET"] = d()
    for k, v in over.items():
        p[k] = v
    return p


FAILED = []


def check(label, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + label + ("" if cond else "   " + str(detail)))
    if not cond:
        FAILED.append(label)


def raises(name, p, **params):
    try:
        render(name, p, **params)
    except Raise as e:
        return str(e)
    return None


def main():
    SET = "SET_GCODE_VARIABLE MACRO=_BEACON_SETTINGS VARIABLE=extruder VALUE=\"'%s'\""

    # --- _VRTX_BEACON_USE ----------------------------------------------------------
    for n, ext in ((0, "extruder"), (2, "extruder2")):
        lines, _ = render("_VRTX_BEACON_USE", state(), T=n)
        check("USE T=%d points the Beacon macros at %s" % (n, ext), lines == [SET % ext], lines)
    lines, _ = render("_VRTX_BEACON_USE", state(), T=7)
    check("USE of an unknown tool does nothing", lines == [], lines)

    # --- _VRTX_BEACON_MOUNT --------------------------------------------------------
    lines, _ = render("_VRTX_BEACON_MOUNT", state(tool=0), T=0)
    check("MOUNT of the mounted tool: no change, just USE", lines == ["_VRTX_BEACON_USE T=0"], lines)
    lines, _ = render("_VRTX_BEACON_MOUNT", state(tool=2), T=0)
    check("MOUNT from another tool: home check, hop, SELECT_TOOL, check, USE",
          lines == ["_BEACON_MAYBE_HOME", "_BEACON_Z_HOP", "SELECT_TOOL T=0",
                    "_VRTX_BEACON_MOUNT_CHECK T=0", "_VRTX_BEACON_USE T=0"], lines)
    p = state(tool=-1)
    p["gcode_macro T1"] = d()
    lines, _ = render("_VRTX_BEACON_MOUNT", p, T=1)
    check("MOUNT uses the T1 macro when VRTX has one", "T1" in lines and "SELECT_TOOL T=1" not in lines, lines)
    check("MOUNT of an unknown tool is an error", raises("_VRTX_BEACON_MOUNT", state(), T=9) is not None)
    check("MOUNT check: wrong tool", raises("_VRTX_BEACON_MOUNT_CHECK", state(tool=1), T=0) is not None)
    check("MOUNT check: changer not ready", raises("_VRTX_BEACON_MOUNT_CHECK", state(tool=0, status="error"), T=0) is not None)
    check("MOUNT check: all good", raises("_VRTX_BEACON_MOUNT_CHECK", state(tool=0), T=0) is None)

    # --- reference tool ------------------------------------------------------------
    lines, _ = render("_VRTX_BEACON_REFERENCE", state())
    check("REFERENCE defaults to the VRTX reference tool", lines == ["_VRTX_BEACON_MOUNT T=0"], lines)
    p = state()
    p["gcode_macro _VRTX_BEACON_SETTINGS"] = d(reference_tool=1)
    lines, _ = render("_VRTX_BEACON_REFERENCE", p)
    check("REFERENCE honours reference_tool", lines == ["_VRTX_BEACON_MOUNT T=1"], lines)

    # --- wrapper commands ----------------------------------------------------------
    for w, real in (("VRTX_BEACON_FULL_CALIBRATE", "BEACON_FULL_CALIBRATE"),
                    ("VRTX_BEACON_TRUE_ZERO", "BEACON_TRUE_ZERO"),
                    ("VRTX_BEACON_CREATE_SCAN_COMPENSATION_MESH", "BEACON_CREATE_SCAN_COMPENSATION_MESH")):
        lines, _ = render(w, state(), SAVE=0)
        check("%s: reference tool first, then the real command with the parameters" % w,
              lines == ["_VRTX_BEACON_REFERENCE", real + " SAVE=0"], lines)

    # --- print start ---------------------------------------------------------------
    lines, _ = render("VRTX_BEACON_START_PRINT", state(), EXTRUDER_TEMP=250, INITIAL_TOOL=2)
    check("START_PRINT: arm, point at the initial tool, start",
          lines == ["SET_GCODE_VARIABLE MACRO=_VRTX_BEACON_STATE VARIABLE=armed VALUE=1",
                    "_VRTX_BEACON_USE T=2",
                    "START_PRINT EXTRUDER_TEMP=250 INITIAL_TOOL=2"], lines)
    lines, _ = render("VRTX_BEACON_START_PRINT", state(tool=1), EXTRUDER_TEMP=250)
    check("START_PRINT without INITIAL_TOOL uses the mounted tool",
          "_VRTX_BEACON_USE T=1" in lines and lines[-1] == "START_PRINT EXTRUDER_TEMP=250 INITIAL_TOOL=1", lines)
    check("START_PRINT without INITIAL_TOOL and no tool mounted is an error",
          raises("VRTX_BEACON_START_PRINT", state(tool=-1), EXTRUDER_TEMP=250) is not None)
    check("START_PRINT with an unknown tool is an error",
          raises("VRTX_BEACON_START_PRINT", state(), INITIAL_TOOL=5) is not None)
    p = state()
    p["toolchanger"] = None
    del p["toolchanger"]
    check("START_PRINT without a toolchanger is an error",
          raises("VRTX_BEACON_START_PRINT", p, INITIAL_TOOL=0) is not None)

    check("START_CHECK: plain START_PRINT is refused", raises("_VRTX_BEACON_START_CHECK", state()) is not None)
    p = state()
    p["gcode_macro _VRTX_BEACON_STATE"] = d(armed=1)
    lines, _ = render("_VRTX_BEACON_START_CHECK", p)
    check("START_CHECK: armed start passes and disarms",
          lines == ["SET_GCODE_VARIABLE MACRO=_VRTX_BEACON_STATE VARIABLE=armed VALUE=0"], lines)

    # --- hook slots ----------------------------------------------------------------
    p = state()
    p["gcode_macro _VRTX_BEACON_STATE"] = d(armed=1)
    lines, _ = render("_USER_START_PRINT_BEFORE_HOMING", p, INITIAL_TOOL=2)
    check("BEFORE_HOMING: check, reference tool's heater, user slot",
          lines == ["_VRTX_BEACON_START_CHECK", "_VRTX_BEACON_USE T=0",
                    "_VRTX_BEACON_USER_BEFORE_HOMING INITIAL_TOOL=2"], lines)
    lines, _ = render("_USER_START_PRINT_AFTER_HEATING_BED", state(), INITIAL_TOOL=2)
    check("AFTER_HEATING_BED: reference tool mounted, user slot",
          lines == ["_VRTX_BEACON_REFERENCE", "_VRTX_BEACON_USER_AFTER_HEATING_BED INITIAL_TOOL=2"], lines)
    lines, _ = render("_USER_START_PRINT_PARK", state(), INITIAL_TOOL=2)
    check("PARK: initial tool mounted, user slot",
          lines == ["_VRTX_BEACON_MOUNT T=2", "_VRTX_BEACON_USER_PARK INITIAL_TOOL=2"], lines)
    lines, _ = render("_USER_START_PRINT_PARK", state())
    check("PARK without INITIAL_TOOL mounts nothing", lines == ["_VRTX_BEACON_USER_PARK"], lines)

    # --- end of print --------------------------------------------------------------
    lines, _ = render("_USER_END_PRINT_PARK", state(tool=2))
    check("END PARK: put the tool back, then the user slot",
          lines == ["_VRTX_BEACON_END_DROP", "_VRTX_BEACON_USER_END_PRINT_PARK"], lines)
    p = state(tool=2); p["gcode_macro _VRTX_BEACON_SETTINGS"].drop_at_end = 0
    lines, _ = render("_USER_END_PRINT_PARK", p)
    check("END PARK: drop_at_end 0 keeps the tool", lines == ["_VRTX_BEACON_USER_END_PRINT_PARK"], lines)
    lines, _ = render("_VRTX_BEACON_END_DROP", state(tool=2))
    check("END DROP: VRTX_DROP_TOOL with FORCE=1 (the print still counts as running)", lines == ["VRTX_DROP_TOOL FORCE=1"], lines)
    lines, echo = render("_VRTX_BEACON_END_DROP", state(tool=-1))
    check("END DROP: an empty carriage does nothing", all(l.startswith("RESPOND") for l in lines) and "empty" in lines[0], lines)
    lines, echo = render("_VRTX_BEACON_END_DROP", state(tool=2, status="error"))
    check("END DROP: a changer in error only tells, never raises", all(l.startswith("RESPOND") for l in lines) and "stays on the carriage" in lines[0], lines)
    p = state(tool=2); p["toolhead"].homed_axes = "x"
    lines, echo = render("_VRTX_BEACON_END_DROP", p)
    check("END DROP: not homed only tells", all(l.startswith("RESPOND") for l in lines) and "not homed" in lines[0], lines)

    # --- after a tool change -------------------------------------------------------
    lines, _ = render("VRTX_USER_AFTER_T", state(tool=1), T=1)
    check("AFTER_T: point at the new tool, update the expansion offset, user slot",
          lines == ["_VRTX_BEACON_USE T=1", "_BEACON_UPDATE_NOZZLE_TEMP_OFFSET",
                    "_VRTX_BEACON_USER_AFTER_T T=1"], lines)
    p = state(tool=1)
    del p["gcode_macro _BEACON_UPDATE_NOZZLE_TEMP_OFFSET"]
    lines, _ = render("VRTX_USER_AFTER_T", p, T=1)
    check("AFTER_T without the Beacon update macro skips it", "_BEACON_UPDATE_NOZZLE_TEMP_OFFSET" not in lines, lines)

    # --- check ---------------------------------------------------------------------
    def cfg(**over):
        c = {
            "gcode_macro _VRTX_T_DONE": d(gcode="... VRTX_USER_AFTER_T T=1"),
            "gcode_macro _USER_START_PRINT_BEFORE_HOMING": d(gcode="_VRTX_BEACON_START_CHECK"),
            "gcode_macro _USER_START_PRINT_AFTER_HEATING_BED": d(gcode="_VRTX_BEACON_REFERENCE"),
            "gcode_macro _USER_START_PRINT_PARK": d(gcode="_VRTX_BEACON_MOUNT"),
            "gcode_macro _USER_END_PRINT_PARK": d(gcode="_VRTX_BEACON_END_DROP"),
            "gcode_macro VRTX_USER_AFTER_T": d(gcode="_VRTX_BEACON_USE"),
            "gcode_macro M109": d(gcode=""),
        }
        c.update(over)
        return c

    class Cfg(dict):
        """configfile.config: a dict whose missing keys read as undefined, like Klipper's."""

    def chk(c, **over):
        p = state(**over)
        p["configfile"] = d(config=Cfg(c))
        lines, _ = render("VRTX_BEACON_CHECK", p)
        return lines

    echo = chk(cfg())
    check("CHECK: heater hooks seen", any("heater hooks of the Beacon macros are loaded" in e for e in echo), echo)
    check("CHECK: everything wired is all good", any("all good" in e for e in echo) and not any("FAIL" in e for e in echo), echo)
    echo = chk(cfg(**{"gcode_macro _USER_START_PRINT_PARK": d(gcode="G4 P1")}))
    check("CHECK: a slot replaced by something else is reported", any("FAIL" in e and "_user_start_print_park" in e for e in echo), echo)
    echo = chk(cfg(**{"gcode_macro _USER_END_PRINT_PARK": d(gcode="G4 P1")}))
    check("CHECK: a replaced END_PRINT_PARK slot is reported", any("FAIL" in e and "_user_end_print_park" in e for e in echo), echo)
    echo = chk(cfg(**{"gcode_macro _VRTX_T_DONE": d(gcode="nothing")}))
    check("CHECK: a VRTX without the hook is reported", any("does not call VRTX_USER_AFTER_T" in e for e in echo), echo)

    print("\n%d failed" % len(FAILED) if FAILED else "\nall checks passed")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
