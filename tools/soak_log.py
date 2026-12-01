#!/usr/bin/env python3
"""Record the product's serial output for a fixed time and summarize reliability.

  python tools/soak_log.py --port COM5 --minutes 15 --name soak1
  python tools/soak_log.py --replay some.log --name test      (no board needed)

Writes data/trials/<name>.log (raw lines) and data/trials/<name>_summary.txt.
Close other serial programs first. The board must be in product mode.
"""
import argparse
import os
import re
import time

PRED = re.compile(r"PRED,tick_ms=(\d+),fill=(\d+),pred=(\d+),shown=(\d+).*?fault=(\d+)")
PROD = re.compile(r"PRODUCT,tick_ms=(\d+),shown=(\d+),fault=(\d+),drops=(\d+),"
                  r"stack_hw_sensor=(\d+),stack_hw_infer=(\d+),stack_hw_ui=(\d+),"
                  r"stack_hw_console=(\d+),heap_free=(\d+),heap_min=(\d+)")


BTN = re.compile(r"BUTTON,tick_ms=(\d+),mask=(\d+)")
UIL = re.compile(r"UI,tick_ms=(\d+)")
LAT = re.compile(r"LAT,tick_ms=(\d+),shown=(\d+),sample_to_pred_ms=(\d+),sample_to_lcd_ms=(\d+)")


def summarize(lines):
    import statistics
    ticks, shown, faults, preds = [], {}, 0, 0
    prods, buttons, uis, lats = [], [], [], []
    for ln in lines:
        m = PRED.search(ln)
        if m:
            preds += 1
            ticks.append(int(m.group(1)))
            shown[m.group(4)] = shown.get(m.group(4), 0) + 1
            faults += int(m.group(5))
        m = PROD.search(ln)
        if m:
            prods.append([int(x) for x in m.groups()])
        m = BTN.search(ln)
        if m:
            buttons.append((int(m.group(1)), int(m.group(2))))
        m = UIL.search(ln)
        if m:
            uis.append(int(m.group(1)))
        m = LAT.search(ln)
        if m:
            lats.append((int(m.group(3)), int(m.group(4))))
    out = []
    if not ticks:
        return ["No PRED lines found. Is the board in product mode and the port free?"]
    gaps = [b - a for a, b in zip(ticks, ticks[1:])]
    resets = sum(1 for g in gaps if g < 0)
    pos = [g for g in gaps if g >= 0]
    dur = (ticks[-1] - ticks[0]) / 1000.0
    out.append(f"duration (board ticks)  : {dur:.0f} s")
    out.append(f"PRED lines              : {preds} (expected about {dur:.0f})")
    out.append(f"max gap between PRED    : {max(pos) if pos else 0} ms")
    out.append(f"gaps over 1500 ms       : {sum(1 for g in pos if g > 1500)}")
    out.append(f"possible hangs (>5 s)   : {sum(1 for g in pos if g > 5000)}")
    out.append(f"board restarts (tick drop): {resets}")
    out.append(f"PRED lines with fault=1 : {faults}")
    out.append("shown-state histogram   : " + ", ".join(f"{k}:{v}" for k, v in sorted(shown.items())))
    # run-length timeline of the displayed (stable) state
    runs, cur, start = [], None, None
    for ln in lines:
        m = PRED.search(ln)
        if not m:
            continue
        t, st = int(m.group(1)), m.group(4)
        if st != cur:
            if cur is not None:
                runs.append((start, cur, (t - start) / 1000.0))
            cur, start = st, t
    if cur is not None:
        runs.append((start, cur, (ticks[-1] - start) / 1000.0))
    names = {"0": "SAFE", "1": "OPEN", "2": "RISK", "255": "WAIT"}
    short = [r for r in runs if r[2] < 5]
    out.append(f"displayed-state changes : {max(len(runs) - 1, 0)}; runs shorter than 5 s: {len(short)}")
    t0 = ticks[0]
    for st_, state, dur in runs[:40]:
        out.append(f"  t={((st_ - t0) / 1000):6.0f} s  {names.get(state, state):<5} {dur:6.1f} s"
                   + ("   <- short" if dur < 5 else ""))
    if len(runs) > 40:
        out.append(f"  ... {len(runs) - 40} more runs")
    if prods:
        out.append(f"PRODUCT lines           : {len(prods)}")
        out.append(f"max dropped samples     : {max(p[3] for p in prods)}")
        out.append("min stack high-water    : sensor={} infer={} ui={} console={} words".format(
            *(min(p[i] for p in prods) for i in (4, 5, 6, 7))))
        out.append(f"free heap first/last/min: {prods[0][8]} / {prods[-1][8]} / {min(p[9] for p in prods)} bytes"
                   f"  (change first->last: {prods[-1][8] - prods[0][8]:+d})")
    out.append(f"BUTTON events           : {len(buttons)}")
    if buttons:
        delays, none = [], []
        for t, mask in buttons:
            nxt = [u - t for u in uis if 0 <= u - t <= 500]
            if nxt:
                delays.append(min(nxt))
            else:
                none.append(mask)
        out.append(f"  with a UI response <=500 ms: {len(delays)}"
                   + (f", max delay {max(delays)} ms" if delays else ""))
        out.append(f"  without a UI line     : {len(none)} (masks {sorted(set(none))}; "
                   "RIGHT on the product page and LEFT without an alarm are expected to have none)")
    if lats:
        out.append(f"state changes (LAT)     : {len(lats)}; sample_to_pred median "
                   f"{statistics.median(l[0] for l in lats):.0f} ms, max {max(l[0] for l in lats)} ms; "
                   f"sample_to_lcd median {statistics.median(l[1] for l in lats):.0f} ms, "
                   f"max {max(l[1] for l in lats)} ms")
    return out


def what_if(lines, confirms=(2, 3, 4, 5, 6, 8, 10)):
    """Replay the logged pred values with a different confirmation count N.
    Post-hoc analysis of one log: it motivates an improvement, it does not prove it."""
    seq = []
    for ln in lines:
        m = PRED.search(ln)
        if m:
            seq.append((int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))))
    if not seq:
        return []
    out = ["what-if: displayed-state changes if the confirmation count were N "
           "(replay of the logged pred values; N=2 is the current firmware)"]
    for n in confirms:
        shown, recent, changes, starts = seq[0][3], [], 0, [seq[0][0]]
        for tick, fill, pred, _ in seq:
            if fill < 10:
                recent = []
                continue
            recent = (recent + [pred])[-n:]
            if len(recent) == n and len(set(recent)) == 1 and recent[0] != shown:
                shown = recent[0]
                changes += 1
                starts.append(tick)
        short = sum(1 for a, b in zip(starts, starts[1:]) if (b - a) < 5000)
        out.append(f"  N={n:2d}: {changes:2d} changes, {short} runs under 5 s, "
                   f"extra detection delay vs N=2: {n - 2} s")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--name", required=True)
    ap.add_argument("--replay")
    ap.add_argument("--what-if", action="store_true",
                    help="also print the confirmation-count what-if analysis")
    a = ap.parse_args()
    os.makedirs("data/trials", exist_ok=True)
    raw_path = f"data/trials/{a.name}.log"
    lines = []
    if a.replay:
        lines = open(a.replay, encoding="utf-8", errors="replace").read().splitlines()
        open(raw_path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    else:
        if not a.port:
            ap.error("--port is required unless --replay is used")
        import serial
        end = time.time() + a.minutes * 60
        with serial.Serial(a.port, a.baud, timeout=1.0) as ser, \
                open(raw_path, "w", encoding="utf-8") as f:
            print(f"Recording {a.minutes:g} min to {raw_path} (Ctrl+C stops early) ...")
            try:
                while time.time() < end:
                    ln = ser.readline().decode("ascii", "replace").strip()
                    if ln:
                        f.write(ln + "\n")
                        lines.append(ln)
            except KeyboardInterrupt:
                print("stopped early")
    text = summarize(lines)
    if a.what_if:
        text += what_if(lines)
    open(f"data/trials/{a.name}_summary.txt", "w", encoding="utf-8").write("\n".join(text) + "\n")
    print("\n".join(text))


if __name__ == "__main__":
    main()
