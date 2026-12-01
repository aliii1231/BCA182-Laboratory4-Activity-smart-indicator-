# Smart Storage Indicator

An offline-first storage-condition classifier for the RT-Thread RT-Spark board (STM32F407ZGT6, 168 MHz) running FreeRTOS. The firmware samples AHT21 temperature/relative humidity and AP3216C ambient light/proximity, classifies 10-second windows on the MCU, and reports the result locally on the LCD, LED matrix, red/blue LEDs, and buzzer. Network access is not required for sensing or inference.

This is an experimental prototype, not a certified food-safety, pharmaceutical-storage, or medical device. Do not rely on it for safety-critical decisions.

## Classification States

| State | Condition | Local output |
|---|---|---|
| 0 — `SAFE` | Closed/dark storage under the captured normal conditions | LCD `SAFE`; green LED-matrix pattern |
| 1 — `OPEN` | Access cue such as light exposure or nearby hand | LCD `OPEN`; blue LED indication |
| 2 — `RISK` | Sustained adverse temperature or humidity exposure | LCD `RISK`; red indication and buzzer alarm |

Outputs are driven by the firmware; the state names describe the prototype classifier and are not safety guarantees.

## Hardware & Pinout Summary

Mappings below reflect the firmware configuration and board schematic. AP3216C and ICM I²C2 use PF0/PF1 in firmware; the older Task 2 pin table lists a different mapping.

| Peripheral | Firmware mapping / status |
|---|---|
| AHT21 | Software I²C: PE0=SCL, PE1=SDA; address `0x38` |
| AP3216C | I²C2: PF1=SCL, PF0=SDA; address `0x1E` |
| ICM-20608-G | Shared I²C2 PF1/PF0; address `0x68`; WHO_AM_I `0xAF` observed |
| ST7789V3 LCD | FSMC, NE3=PG10, A18=PD13; reset PD3, TE PD6, backlight PF9; 240×240 panel |
| SK6805 LED matrix | 19 LEDs; data PA7, enable PF2 |
| Discrete LEDs | Red PF12 and blue PF11 are driven; green PF14 is shown in the schematic but not driven by the current firmware |
| Buzzer | PB0, TIM3 PWM |
| Buttons | Active-low: Up PC5, Down PC1, Left PC0, Right PC4 |
| Serial console | USART1: PA9 TX, PA10 RX, 115200 baud |
| RTC | STM32 internal RTC using LSE; date/time can be set from the serial console |

The ICM-20608-G is used for diagnostics. SPI flash, microSD, Wi-Fi, and IR are service/board peripherals and are not used by the classifier; storage and Wi-Fi reporting are not implemented as product functions. CAN, RS485, USB, and expansion headers are unused.

## Key Verified Results

Results below refer to the frozen firmware tag `fw-test-v1` (commit `a45115d`) and the checked-in reports/evidence.

- **ML model:** Logistic Regression, `C=0.03`, using 11 absolute features over a 10-sample window (`fill=10`) and `N=2` consecutive predictions for state confirmation. Held-out accuracy was `83.3%` (30/36), versus `58.3%` for the threshold rule. False `RISK` predictions were 0/24 for the selected model and 12/24 for the threshold rule (50%). The exported C arrays occupy 1,888 bytes. Feature extraction took `4 µs`; measured sample-to-prediction latency was `13 ms`; sample-to-LCD latency was `35–49 ms` in the recorded fault-injection evidence.
- **Soak test (`soak15_recheck`):** `899 s`, with 900 `PRED` lines; no gaps over 1,500 ms, hangs, restarts, injected/runtime faults, or dropped samples. Free heap stayed at `15,288` bytes (`+0` drift). Minimum task stack high-water marks were sensor `109`, infer `148`, UI `264`, console `272` words.
- **Offline test (`offline5`):** Airplane Mode run recorded as `299 s`, with 300 `PRED` lines; no hangs or restarts. Four button events had UI responses, with maximum measured latency `3 ms`. The `--what-if` replay showed `N=5` removes all displayed-state runs shorter than 5 s, with 3 s extra detection delay relative to `N=2`.
- **Live evaluation:** 60 trials (20 per state). Graded window accuracy was `55/60` (`91.7%`); final displayed state was correct in `58/60` (`96.7%`). `SAFE`: `20/20` (100%); `OPEN`: `17/20` (85%; with hand `10/10`, no hand `7/10`); `RISK`: `18/20` (90%). False `RISK` alarms occurred in `1/40` SAFE/OPEN trials (`2.5%`), within the `≤5%` target.
- **Fault injection:** The serial evidence shows `fault=1` handling, a button UI response 2 ms after the button event during injection, and recovery after the injected fault ended and the 10-sample window refilled. See [fault injection evidence](docs/evidence/fault_injection.txt).

## Repository Structure

| Path | Contents |
|---|---|
| `src/` | Firmware application, sensor, inference, UI, and board modules |
| `include/` | Firmware headers, board configuration, and exported model data |
| `ml/` | Dataset builder, training/evaluation, C exporter, and generated reports/artifacts |
| `tools/` | Serial capture, data-quality, trial, and soak utilities |
| `data/` | Raw sensor captures, manifests, exclusions, and trial records/summaries |
| `docs/` | Product design, board bring-up, and evidence documentation |
| `scripts/` | FreeRTOS kernel fetch script |
| `lib/FreeRTOS/` | FreeRTOS kernel and port sources |

## Build, Flash & Reproducibility

Run commands from the repository root in PowerShell. Install PlatformIO Core and the `ststm32` platform first.

```powershell
# Fetch FreeRTOS Kernel V11.1.0 if lib/FreeRTOS/Source is absent
powershell -ExecutionPolicy Bypass -File scripts/fetch_freertos.ps1

# Build and flash through ST-LINK
pio run -e rt_spark_f407
pio run -e rt_spark_f407 -t upload

# Open the serial monitor at the configured 115200 baud
pio device monitor -b 115200
```

The fetch script downloads the official FreeRTOS Kernel release from GitHub. For ML reproduction, install `ml/requirements.txt` in a Python environment, then run:

```powershell
python ml/build_dataset.py
python ml/train.py --cv-only
python ml/train.py --final
python ml/export_c.py
```

`--cv-only` selects using training sessions; `--final` evaluates the selected model on held-out test sessions and writes the frozen artifacts. The C exporter writes generated model files under `include/` and its report under `ml/out/`; ML reproduction therefore updates generated artifacts in addition to README documentation.

To summarize the checked-in live trials and replay the soak summary from a captured log:

```powershell
python tools/trial_summary.py
python tools/soak_log.py --replay data/trials/soak15_recheck.log --name soak15_recheck
```

The capture and replay scripts can write files under `data/`; use the checked-in summaries when you only need to review recorded results. For serial capture syntax and output paths, see [`tools/README.md`](tools/README.md).

## Documentation & Evidence Links

- [Task 1: Product Concept and Design](docs/Task1_Product_Concept_and_Design.md)
- [Task 2: Board Bring-Up and Hardware Diagnostics](docs/Task2_Board_Bringup_Diagnostics.md)
- [Dataset build report](ml/out/dataset_report.md)
- [Cross-validation results](ml/out/cv_results.md)
- [Held-out test results](ml/out/test_results.md)
- [C model export report](ml/out/export_report.md)
- [Live trial records](data/trials/trials.csv)
- [Offline test summary](data/trials/offline5_summary.txt)
- [Offline timeline and `N` what-if summary](data/trials/offline5_timeline_summary.txt)
- [Soak recheck summary](data/trials/soak15_recheck_summary.txt)
- [Fault injection evidence](docs/evidence/fault_injection.txt)
- [Product run evidence](docs/evidence/product_run.txt)

`docs/Lab4_Final_Report.md` is not present in this repository.
