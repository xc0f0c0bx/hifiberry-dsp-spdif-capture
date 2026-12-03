# HiFiBerry DSP add-on: S/PDIF capture to the Pi + 192 kHz double-precision program

Record (or visualize) whatever arrives on the **optical/S/PDIF input of a HiFiBerry DSP add-on** on the
Raspberry Pi underneath it, while the DSP keeps playing it through its normal processing.

Two independent pieces:

| piece | what | where |
|---|---|---|
| Linux driver | `dsp_capture` option for the `hifiberry_dacplus` machine driver / `hifiberry-amp100` overlay: adds an ALSA capture device for the I2S data-in line (GPIO20) | [`kernel/`](kernel/) |
| DSP program | HiFiBerry's DSP add-on program v15 with all filter banks in double precision at a 192 kHz core ("DP192"), plus a variant that sends the S/PDIF input to the Pi | [`dsp/`](dsp/), [`tools/`](tools/) |

Tested on a Raspberry Pi 4 (kernel 6.18, Raspberry Pi OS based) with an **Amp100** and a **DSP add-on**.

```
optical IN ─► S/PDIF RX ─┬─► ASRC7 ─► DSP core (192 kHz) ─► outputs            (unchanged)
                         └─► ASRC2 ─► SDATA_OUT3 ─► Pi GPIO20 (I2S data in) ─► ALSA capture
```

---

## 1. Kernel: `dsp_capture`

[`kernel/0001-ASoC-bcm-hifiberry_dacplus-add-optional-DSP-add-on-c.patch`](kernel/) applies to
[raspberrypi/linux](https://github.com/raspberrypi/linux) `rpi-6.18.y` (44 lines, `git am`-ready, signed off).

- New DT property `hifiberry-dacplus,dsp_capture`. When set, the DAI link gets a second codec, HiFiBerry's
  existing `hifiberry,dacplusdsp` dummy codec, which provides the capture DAI.
- The PCM512x stays codec 0 and keeps playback, clocking and all mixer controls. Card name, playback device and
  controls are unchanged.
- `startup`/`shutdown` return early for capture streams, so a recording never toggles the LEDs or the amp mute GPIO.
- `hifiberry-amp100` overlay: new parameter `dsp_capture` (enables a dormant `dacplusdsp-codec` node and sets the property).
- Capture always runs at the playback sample rate (one shared I2S link).

```
# /boot/firmware/config.txt
dtoverlay=hifiberry-amp100,dsp_capture
```
After a reboot, `arecord -l` lists a capture device on the HiFiBerry card.

### Without rebuilding the kernel
[`kernel/out-of-tree/`](kernel/out-of-tree/) builds the same change as a separate module
(`snd-soc-hifiberry-amp100cap`, compatible `nexx,hifiberry-amp100-capture`) plus its own overlay, from the
stock driver source of the running kernel series. Needs the kernel headers, gcc and dtc.

```
./build_install.sh build      # fetch hifiberry_dacplus.c + pcm512x.h for this kernel series, patch, compile
./build_install.sh install    # module -> /lib/modules/$(uname -r)/extra, overlay -> /boot/firmware/overlays,
                              # config.txt: dtoverlay=hifiberry-amp100 -> hifiberry-amp100-capture (backup kept)
sudo reboot
./build_install.sh rollback   # restore the config.txt backup, then reboot
```
Rebuild after every kernel update, otherwise the module does not load and the card disappears (`rollback` restores stock).

---

## 2. DSP: route S/PDIF to the Pi

The DSP add-on's SDATA_OUT3 is wired to the Pi's I2S data-in (GPIO20). Five register writes send the S/PDIF
receiver there through a spare ASRC. **No program change:** program, checksum and every parameter address stay the
same, so stored settings keep working. The idea follows HiFiBerry's own `spdif2pi` (DAC+ DSP); on the DSP add-on that
script's ASRC6 drives the amp outputs, so this uses ASRC2, which the program does not use.

| register | name | v15 / DP192 | capture |
|---|---|---|---|
| 0xF102 | ASRC_INPUT2 | 0x0000 | 0x0003 (S/PDIF receiver) |
| 0xF142 | ASRC_OUT_RATE2 | 0x0000 | 0x0004 (SDATA_OUT3 rate) |
| 0xF194 | SOUT_SOURCE20 | 0x003B (ASRC7) | 0x0013 (ASRC2) |
| 0xF195 | SOUT_SOURCE21 | 0x003B (ASRC7) | 0x0000 |
| 0xF21C | SERIAL_BYTE_7_0 | 0x0040 | 0x6C40 (SDATA_OUT3 clock slave on the Pi's I2S clocks) |

The tap carries the raw input (after the ASRC, before volume/EQ/crossover) at the Pi's I2S rate; the ASRC converts
44.1/48/96 kHz sources. Measured on the DSP add-on after applying it: ASRC_LOCK 0xF580 went 0xC3 → 0xC7 (ASRC2 locked,
bit = 1 means locked), ASRC2 ratio 0xF584 = 0x1000 (48 kHz in / 48 kHz out), ASRC7 ratio, S/PDIF lock, audio
and checksum unchanged.

### Try it in RAM first
[`tools/tap_trial.sh`](tools/tap_trial.sh) uses sigmatcpserver's REST API on the Pi (port 13141):
```
./tap_trial.sh show     # the 5 registers, ASRC lock and ratios
./tap_trial.sh apply    # write the capture values, with readback check
./tap_trial.sh revert   # write the original values back (a power cycle does the same)
```
Then a recording from the new capture device (e.g. `pw-record` on its PipeWire node, with playback running, see Limits) should contain the optical input.

### Make it permanent
Use the `-spdifcapture` profile and EEPROM image instead of the plain one (HiFiBerry's usual profile install).
Both have the same program checksum, because only registers differ.

[`tools/make_tap_profile.py`](tools/make_tap_profile.py) adds the five registers to any v15-layout profile XML and
its self-boot image (`--revert` removes them). It checks the image against the XML pages and that the program is
unchanged.

---

## 3. DSP program "DP192"

HiFiBerry's DSP add-on program **v15** with two changes, made by script from HiFiBerry's own
`dspaddon/dsp-addon-v15.dspproj` ([hifiberry/dspprofiles](https://github.com/hifiberry/dspprofiles)):

1. All 8 filter banks (IIR_A–D, IIR_L/R, ToneControl_L/R) switched from *Second Order › Single Precision ›
   Multichannel* to *Double Precision* (`EQGenFilterDPS300Alg`); same layout, stages and wiring.
2. Core rate 192 kHz (`START_PULSE` 4, `ASRC_OUT_RATE0/1/7` = 5).

**Why:** at a 192 kHz core, single-precision biquads cannot realize low-frequency filters (e.g. a 140 Hz LR4
crossover or a 68 Hz room-correction PEQ came out level-dependent or flat). Double precision fixes that.

| | v15 (96 kHz) | DP192 |
|---|---|---|
| checksum | F195C42F… | `0FD794A304179760F9A1DBE8AC23AC95` |
| core | 96 kHz | 192 kHz |
| load | – | 781 cycles = 51 % at 192 kHz (v15 single precision at 192 kHz: 777) |
| parameter addresses | | every DM0 parameter **+4** (e.g. enableSPDIF 4750 → 4754, volumeLimitPi 37 → 41, IIR_A 375 → 379); the profile metadata lists the new addresses |
| filter coefficients | 5 words 8.24 | unchanged format |

Stored settings are keyed by the program checksum, so settings saved for v15 are not applied to DP192.

In the web UI the profiles are listed as "DSP add-on DP192 (192 kHz)" and "DSP add-on DP192 (192 kHz) + S/PDIF capture",
as community profiles (`author` / `authorURL` metadata), not made by HiFiBerry.

Reproduce the project byte for byte:
```
python3 tools/to_double_precision.py dsp-addon-v15.dspproj a.dspproj
python3 tools/set_core_rate.py a.dspproj dsp-addon-v15-dp192.dspproj 192
sha256sum dsp-addon-v15-dp192.dspproj   # 932aa37a1d4f2945…
```
The tools edit the .NET BinaryFormatter file with a lossless reader/writer (`tools/nrbf.py`) and refuse to work if a
round trip is not byte-identical. Don't save the result from SigmaStudio by script (that has written 16 KB stubs);
the GUI export of XML/EEPROM works.

Running on a DSP add-on since 2026-11-12.

---

## Files

| file | what | sha256 (first 16) |
|---|---|---|
| `dsp/dsp-addon-v15-dp192.dspproj` | SigmaStudio 4.7 project (DP192) | `932aa37a1d4f2945` |
| `dsp/dsp-addon-192-15dp.xml` | profile, DP192 | `5e0a524c0566505c` |
| `dsp/eeprom-192-15dp.bin` | self-boot EEPROM image, DP192 | `de0cfd53fedf0989` |
| `dsp/dsp-addon-192-15dp-spdifcapture.xml` | profile, DP192 + S/PDIF capture | `d1d41f51639b9359` |
| `dsp/eeprom-192-15dp-spdifcapture.bin` | self-boot EEPROM image, DP192 + S/PDIF capture | `082b0c33282e73d4` |

Full hashes: [SHA256SUMS](SHA256SUMS).

The two `-spdifcapture` files differ from the plain ones only in the five registers above (plus the EEPROM checksum)
and the " + S/PDIF capture" suffix of the profile name; `make_tap_profile.py` regenerates them byte for byte.

## Limits / notes
- The Pi's I2S clocks come from the card (PCM512x is clock master), so they run only while playback is open. A
  capture-only stream with nothing playing may get no clock; keep a (silent) playback stream open.
- Capture rate = playback rate.
- The `-spdifcapture` profile is meant for setups that use the capture driver. Without it nothing reads SDATA_OUT3.
- `enableSPDIFTransmitterRegister` (4835) is copied unchanged from HiFiBerry's v15 profile.
- DP192 profiles have no `checksum_sha1` metadata yet (HiFiBerry's `tools/enrich-checksums.py` needs a live DSP).

## License
- `kernel/`: GPL-2.0 (changes to Linux kernel sources).
- `dsp/`: derived from [hifiberry/dspprofiles](https://github.com/hifiberry/dspprofiles), MIT, © HiFiBerry Ltd.
- everything else: MIT, see [LICENSE](LICENSE).

Not affiliated with HiFiBerry. Writing DSP programs/EEPROMs can make your sound card misbehave until you restore
a stock profile — use at your own risk.
