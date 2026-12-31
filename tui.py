#!/usr/bin/env python3

import json
import time
import argparse
import sys
import os
import select
import termios
import tty

from pathlib import Path

from rich.console import Console, Group
from rich.table import Table
from rich.live import Live
from rich.text import Text
from rich import box
from rich.spinner import Spinner


console = Console()

urls = {}
traces = {}
file_offset = 0
SCROLL_STEP = 3
POLL_INTERVAL = 0.05
console_high = 0

def write_log(text):
    with open("app.log", "a") as f:
        f.write(text + "\n")



def read_traces(file):
    global urls, traces, file_offset

    # line_read = 0
    changed = False
    file.seek(file_offset)

    while True:
        line = file.readline()
        # line_read += 1
        # write_log(str(line))

        if not line:
            break

        if not line.endswith("\n"):
            file.seek(file_offset)
            break

        file_offset = file.tell()

        try:
            record = json.loads(line)

            if record.get("type") != "printf":
                continue

            event = json.loads(record["data"])

            if event["event"] == "setopt":
                # if traces.get(event["handle"]):
                #     continue

                urls[event["handle"]] = event["url"]
                traces[event["handle"]] = event
                changed = True

            elif event["event"] == "perform":
                if traces.get(event["handle"], {}).get("event") == "perform":
                    continue

                event["url"] = urls.get(event["handle"], "Unknown")
                traces[event["handle"]] = event
                changed = True

        except (json.JSONDecodeError, KeyError):
            continue

    return changed


def get_key():
    fd = sys.stdin.fileno()

    if not select.select([fd], [], [], 0)[0]:
        return None

    key = os.read(fd, 1)

    if key == b"\x1b":
        while select.select([fd], [], [], 0.05)[0]:
            nxt = os.read(fd, 1)
            if not nxt:
                break
            key += nxt
            if nxt == b"~" or (65 <= nxt[0] <= 90) or (97 <= nxt[0] <= 122):
                break

    return key


def create_table(filename, scroll_offset, max_rows):
    table = Table(
        title=f"cURLTrace V3 — {filename}",
        box=box.ROUNDED,
        expand=True
    )



    table.add_column("UID", justify="center", width=7, no_wrap=True)
    table.add_column("PID", justify="center", width=10, no_wrap=True)
    table.add_column("Command", width=10, no_wrap=True)
    table.add_column("URL", style="cyan", ratio=1, no_wrap=True, overflow="ellipsis")
    table.add_column("Duration", width=11, no_wrap=True)
    table.add_column("Result", justify="center", width=17, no_wrap=True)

    rows = list(traces.values())

    visible_rows = rows[scroll_offset:scroll_offset + max_rows]

    for trace in visible_rows:
        uid = str(trace["uid"])
        pid = str(trace["pid"])
        comm = trace.get("comm", "-")
        url = trace.get("url", "Unknown")



        if "result" in trace:
            duration = f'{trace["delta_ms"]} ms'
            result = trace["result"]

            if result == 0:
                result_text = f"[green]OK ({result})[/green]"
            elif result == 6:
                result_text = f"[red]Resolve Error ({result})[/red]"
            elif result == 7:
                result_text = f"[red]Connection Failed ({result})[/red]"
            elif result == 28:
                result_text = f"[red]Timeout ({result})[/red]"
            elif result == 35:
                result_text = f"[red]SSL Error ({result})[/red]"
            else:
                result_text = f"[red]Error ({result})[/red]"

            if result != 0:
                url = f"[red]{url}[/red]"
 

        else:
            duration = Spinner("dots", style="yellow")
            result_text = Spinner("dots", style="yellow")
            

        table.add_row(uid, pid, comm, url, duration, result_text)

    return table


def create_footer(mode, scroll_offset, total_rows, max_rows):
    if mode == "VIEW":
        return Text(
            " VIEW  |  Auto-follow enabled  |  PageUp/PageDown Navigate  |  Ctrl+C Quit",
            style="bold green"
        )

    return Text(
        f" NAVIGATE  |  Rows {scroll_offset + 1}-"
        f"{min(scroll_offset + max_rows, total_rows)} "
        f"|  PageUp/PageDown Scroll (3 rows)  |  q Return to VIEW  |  Ctrl+C Quit",
        style="bold yellow"
    )


def main():
    global console_high

    parser = argparse.ArgumentParser()
    parser.add_argument("file", help="bpftrace JSON output file")
    args = parser.parse_args()

    filename = Path(args.file)

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)

    scroll_offset = 0
    mode = "VIEW"

    try:



        tty.setcbreak(fd)

        with open(filename) as file:
            with Live(
                console=console,
                refresh_per_second=6,
                screen=True
            ) as live:

                while True:
                    loop_start = time.monotonic()
                    
                    new_data = read_traces(file)

                    total_rows = len(traces)

                    max_rows = max(1, console.size.height - 8)

                    max_offset = max(0, total_rows - max_rows)

                    key = get_key()
                    redraw = new_data

                    # Keyboard navigation
                    if key == b"\x1b[5~":       # PageUp
                        mode = "NAVIGATE"
                        scroll_offset = max(0, scroll_offset - SCROLL_STEP)
                        redraw = True

                    elif key == b"\x1b[6~":     # PageDown
                        mode = "NAVIGATE"
                        scroll_offset = min(max_offset, scroll_offset + SCROLL_STEP)
                        redraw = True

                    elif key == b"q" and mode == "NAVIGATE":
                        mode = "VIEW"
                        scroll_offset = max_offset
                        redraw = True

                    # Auto-follow only in VIEW mode
                    if mode == "VIEW":
                        scroll_offset = max_offset

                    if console_high != console.size.height:
                        console_high = console.size.height 
                        redraw = True   

                    if redraw:
                        table = create_table(filename, scroll_offset, max_rows)

                        footer = create_footer(mode, scroll_offset, total_rows, max_rows)

                        live.update( Group(table, footer), refresh=False)

                    elapsed = time.monotonic() - loop_start
                    # write_log("elapsed: " + str(elapsed))
                    time.sleep(max(0.0, POLL_INTERVAL - elapsed))

    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
