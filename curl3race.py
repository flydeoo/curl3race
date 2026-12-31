#!/usr/bin/env python3

import subprocess
import sys
import os
import signal

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

EBPF_SCRIPT = os.path.join(BASE_DIR, "probe.py")
TUI_SCRIPT = os.path.join(BASE_DIR, "tui.py")


def main():
    ebpf = subprocess.Popen(
        [sys.executable, EBPF_SCRIPT, *sys.argv[1:]],
        stdout=subprocess.PIPE,
        stderr=None,
        text=True,
        bufsize=1
    )

    try:
        # Wait for the output file path
        output_file = None

        for line in ebpf.stdout:
            print(line, end="")

            if line.startswith("OUTPUT_FILE="):
                output_file = line.strip().split("=", 1)[1]
                break

        if not output_file:
            raise RuntimeError("Could not obtain eBPF output file.")

        # Launch TUI
        subprocess.run(
            [sys.executable, TUI_SCRIPT, output_file]
        )

    except KeyboardInterrupt:
        pass

    finally:
        ebpf.send_signal(signal.SIGTERM)
        ebpf.wait()

        if ebpf.stdout:
            ebpf.stdout.close()


if __name__ == "__main__":
    main()