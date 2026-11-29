#!/usr/bin/env python3
"""Loads VRTX + the Beacon macros + VRTX-Beacon in real Klipper and runs VRTX_BEACON_CHECK.

    tests/klipper_check.py --klipper ~/klipper --toolchanger ~/klipper-toolchanger \
        --vrtx ~/VRTX --beacon ~/klipper-beacon-macros

Uses the board file and Klipper settings of VRTX's own tests/klipper_check.py (a Linux-host
Klipper build, no hardware). There is no Beacon, so only the macros load and run.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--klipper", required=True)
    ap.add_argument("--toolchanger", required=True)
    ap.add_argument("--vrtx", required=True)
    ap.add_argument("--beacon", required=True)
    a = ap.parse_args()
    vrtx = os.path.abspath(os.path.expanduser(a.vrtx))
    sys.path.insert(0, os.path.join(vrtx, "tests"))
    import klipper_check as vk

    klipper = os.path.abspath(os.path.expanduser(a.klipper))
    kdict = vk.ensure_dict(klipper)
    vk.link_modules(klipper, os.path.expanduser(a.toolchanger))
    tmp = tempfile.mkdtemp(prefix="vrtx-beacon-check-")
    try:
        os.makedirs(os.path.join(tmp, "VRTX"))
        os.symlink(vrtx, os.path.join(tmp, "VRTX", "core"))
        os.symlink(os.path.abspath(os.path.expanduser(a.beacon)), os.path.join(tmp, "beacon_macros"))
        os.symlink(REPO, os.path.join(tmp, "vrtx_beacon"))
        cfg = os.path.join(tmp, "VRTX", "vrtx.cfg")
        subprocess.run([sys.executable, vk.BUILD, "--calibration", "nudge", "--changer", "hotend",
                        "--tools", "3", "-o", cfg], check=True)
        text = open(cfg).read().replace("pin: ^PF5", "pin: ^gpio50")
        text = text.replace("~/printer_data/config/variables.cfg", os.path.join(tmp, "variables.cfg"))
        open(cfg, "w").write(text)
        open(os.path.join(tmp, "my_tools.cfg"), "w").write(vk.board_file("hotend", 3))
        os.makedirs(os.path.join(tmp, "gcodes"))
        open(os.path.join(tmp, "printer.cfg"), "w").write(
            vk.BASE.replace("{tmp}", tmp)
            + "[include my_tools.cfg]\n[include beacon_macros/beacon_macros.cfg]\n"
              "[include beacon_macros/beacon_heater_hooks.cfg]\n[include beacon_macros/beacon_print.cfg]\n"
              "[include VRTX/vrtx.cfg]\n[include vrtx_beacon/vrtx_beacon.cfg]\n")
        open(os.path.join(tmp, "in.gcode"), "w").write("VRTX_BEACON_CHECK\n")
        log = os.path.join(tmp, "klippy.log")
        r = subprocess.run([sys.executable, os.path.join(klipper, "klippy", "klippy.py"),
                            os.path.join(tmp, "printer.cfg"), "-i", os.path.join(tmp, "in.gcode"),
                            "-o", os.path.join(tmp, "out.serial"), "-v",
                            "-d", kdict, "-d", "toolbox=" + kdict, "-l", log],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
        out = r.stdout + (open(log).read() if os.path.exists(log) else "")
        said = [l for l in out.splitlines() if "VRTX-Beacon CHECK" in l and "action_respond" not in l
                and "RESPOND" not in l]
        ok = r.returncode == 0 and "Config error" not in out and "Error loading" not in out
        print("\n".join(said[-15:]) if said else out[-3000:])
        print("ok" if ok else "FAIL")
        sys.exit(0 if ok else 1)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
