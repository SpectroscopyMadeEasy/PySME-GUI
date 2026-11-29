#!/usr/bin/env python3
"""Make the simulated spectrum of the built-in fit example.

    <python with PySME> tools/make_fit_example.py [OUTPUT]

The interface synthesizes the solar example with the "true" values below; the
result is put on an even wavelength grid and given Gaussian noise with a fixed
seed. OUTPUT is pysme_gui/examples/sun_mock.txt unless given. It uses its own
data folder, which is removed afterwards.

The file in the repository was made with PySME 1.2.1. Another PySME version or
model grid can change the last digits (1.3.0rc3: the flux by up to 3e-5). After
making the file anew, run the tests: they fit it.
"""

import csv
import os
import subprocess
import sys
import tempfile
import threading

import numpy as np

import smoke

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRUE_VALUES = {"monh": -0.15, "vsini": 4.0}
STEP = 0.012          # A
SNR = 150.0
SEED = 7


def main():
    output = os.path.abspath(sys.argv[1] if len(sys.argv) > 1
                             else os.path.join(ROOT, "pysme_gui", "examples", "sun_mock.txt"))
    with tempfile.TemporaryDirectory() as work:
        env = dict(os.environ, PYTHONPATH=ROOT, PYSME_GUI_HOME=os.path.join(work, "data"))
        server = subprocess.Popen(
            [sys.executable, "-m", "pysme_gui", "--no-browser", "--port", "0"], cwd=work,
            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        said = []
        threading.Thread(target=lambda: [said.append(line.rstrip()) for line in server.stdout],
                         daemon=True).start()
        try:
            api = smoke.Client(smoke.address(server, said))
            api("new", {})
            api("example", {})
            api("params", {"values": TRUE_VALUES})
            api("run", {"kind": "synth"})
            job = smoke.finished_job(api)
            if job["state"] != "done":
                raise SystemExit(f"The synthesis ended as {job}")
            table = os.path.join(work, "true.csv")
            api("export/csv", {"path": table})
            with open(table, encoding="utf-8") as handle:
                rows = list(csv.DictReader(l for l in handle if not l.startswith("#")))
        finally:
            server.terminate()
            server.wait(timeout=30)

    wave = np.array([float(row["wave"]) for row in rows])
    flux = np.array([float(row["synth"]) for row in rows])
    grid = np.arange(wave[0], wave[-1], STEP)
    noise = np.random.default_rng(SEED).normal(0, 1 / SNR, grid.size)
    np.savetxt(output, np.column_stack(
        [grid, np.interp(grid, wave, flux) + noise, np.full(grid.size, 1 / SNR)]),
        fmt="%.5f", header="wave flux error")
    print(output)


if __name__ == "__main__":
    main()
