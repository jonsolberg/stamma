<p align="center"><img src="assets/icon.png" width="112" alt="Stämma icon"></p>

# Stämma

**Hear each instrument in any song on your PC.** Stämma listens to the music playing on your Windows computer (Spotify, YouTube or any other app). It splits the music into vocals, bass, keys, guitar, drums and "other" with an AI model, and you choose which parts you hear.

Use it to learn a bass line, hear what the keyboard player is doing under the guitars, practise drums without the original drums, or sing along without the lead vocal.

*Stämma* is Swedish for a single part in a piece of music, as in *basstämma* (the bass part) or *sångstämma* (the vocal part).

<p align="center"><img src="docs/screenshot.png" width="720" alt="Stämma: six mixer channels for vocals, bass, keys, guitar, drums and other"></p>

> **[Download the installer](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe)**: Python and the AI model are included, so there's nothing else to install apart from the free VB-CABLE virtual audio cable.

## Features

- **Six parts:** Vocals, Bass, Keys, Guitar, Drums and Other
- **Mixer with a channel for each part,** each with its own level meter
- **Turn any part on or off** with one click, or with keys 1–6
- **Solo** a single part. Press Solo again to bring all parts back.
- **Volume fader for each part** (0–150 %), so you can bring the bass forward without losing the rest. Double-click a fader to reset it.
- **Original** button to compare with the unprocessed music
- **Works with any app** that plays sound: Spotify, YouTube in the browser, VLC, games
- **Smooth changes.** Parts fade in and out when you toggle them, with no clicks, and changes are heard at once.
- **Easy to install.** One installer, no Python needed, no admin rights needed.
- **Helps you set up:** tells you if VB-CABLE is missing and opens the Windows volume mixer for you
- **Three delay settings** to suit fast and slow computers
- Remembers your devices, delay and mix

## How it works

Windows can't hand one app's sound to another app directly, so Stämma uses a free virtual audio cable:

```
Spotify / YouTube  ──►  CABLE Input  ──►  Stämma  ──►  your speakers or headphones
                       (virtual cable)    (AI separation)
```

Stämma reads the music in blocks of a few seconds and splits each block with
[Demucs](https://github.com/adefossez/demucs) (the six-part `htdemucs_6s` model). It then mixes the parts you have chosen and plays the result. Each block is given some of the music before and after it, and neighbouring blocks are crossfaded, so the result plays without gaps.

Because the model needs to hear a little ahead, **the sound is a few seconds behind the music**. That's fine for listening and practising along, but video will be out of sync with the sound.

## Requirements

- Windows 10 or 11, 64-bit
- [VB-CABLE Virtual Audio Device](https://vb-audio.com/Cable/) (free)
- A modern processor with 6 or more cores. Older or slower computers need the *Safe* delay.
- About 1.5 GB of disk space

## Installation

1. **Install VB-CABLE.** Download it from [vb-audio.com/Cable](https://vb-audio.com/Cable/), unzip it, right-click `VBCABLE_Setup_x64.exe`, choose *Run as administrator*, then *Install Driver*. Restart Windows.
2. **Install Stämma.** Download [Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe) (always the latest version) and run it. Windows may warn that the app is from an unknown publisher. Click *More info* and then *Run anyway*.
3. **Send your music to the cable.** Click **Volume mixer** in Stämma (or open *Settings → System → Sound → Volume mixer*). Start Spotify (or the browser) and set its *Output device* to **CABLE Input (VB-Audio Virtual Cable)**. Only that app goes through Stämma, and everything else keeps playing as normal.
4. **Press Start** in Stämma.

To uninstall, use *Settings → Apps → Installed apps → Stämma*.

## Usage

| Control | What it does |
|---|---|
| **Listen to** | Where the music comes from. Choose **CABLE Output (VB-Audio Virtual …)**. |
| **Play on** | Your speakers or headphones. Don't choose the cable here. |
| **Delay** | *Low* about 3 s, *Normal* about 5 s, *Safe* about 8 s. Shorter needs a faster computer. |
| **Volume mixer** | Opens the Windows volume mixer, where you choose which apps play to the cable |
| **Start / Stop** | Starts or stops listening. The first start loads the AI model, which takes a few seconds. |
| **On / Off** | Turn Vocals, Bass, Keys, Guitar, Drums or Other on or off |
| Faders | Volume of each part (100 % = as in the original). Double-click to reset. |
| **Solo** | Hear only that part. Press again to hear everything. |
| **All / None** | Turn every part on or off |
| **Original** | Play the unprocessed music, for comparison |

**Keyboard:** `1`–`6` toggle the parts in the order shown · `A` all parts · `O` original · `Space` start/stop

The status line shows whether the graphics card or the processor is used and how hard it's working. If the load goes above about 90 %, choose a longer delay and press Start again.

## Tips

- **To learn a part, solo it.** To play along with a part, turn just that part off and play it yourself.
- **Keys** covers piano, organ and synths. Guitar and keys are the hardest parts to separate. Expect some bleed between them, especially with distorted guitars and pads.
- Higher-quality sources sound better. Set Spotify to *Very high* audio quality.
- Turn off Windows *Audio enhancements* for the CABLE devices if the sound is distorted.
- To route all sound through Stämma, set **CABLE Input** as the default output in Windows and choose your real speakers under *Play on*.

## Troubleshooting

| Problem | Fix |
|---|---|
| No sound at all | Check that the music app's output is **CABLE Input**, *Listen to* is **CABLE Output** and *Play on* is your speakers. |
| Sound stutters or skips | Choose a longer *Delay*. Close other heavy programs. |
| Load stays above 90 % even with the *Safe* delay | The computer is too slow for the processor version. With an NVIDIA graphics card, [run from source](#run-from-source-with-an-nvidia-graphics-card) to use the graphics card. |
| The app doesn't open, or shows an error | See the log in `%APPDATA%\Stamma\stamma.log`. |
| You hear the music twice | The music app still plays to your speakers as well. Set its output to **CABLE Input** only. |

Settings are saved in `%APPDATA%\Stamma\settings.json`.

## Run from source (with an NVIDIA graphics card)

The installer runs the AI model on the processor. On a computer with an NVIDIA graphics card, Stämma can run from source and use the graphics card, which is much faster and allows the *Low* delay.

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer (tick *Add python.exe to PATH*).
2. Download this repo (*Code → Download ZIP*) and unzip it.
3. Run `install.bat`. It installs PyTorch with CUDA support, Demucs, PySide6 and the audio libraries in a private `.venv` folder, and downloads the AI model.
4. Start the app with `Stamma.bat`. The status line says *Separating on the graphics card*.

## Building the installer

The installer is built by GitHub Actions ([`.github/workflows/build.yml`](.github/workflows/build.yml)) on every push to `main` (as a downloadable build artifact) and when a release is published (attached to the release). To make a new release, create it on GitHub with a tag such as `v1.0.1`. The workflow:

1. installs PyTorch (CPU), Demucs, PySide6 and PyInstaller
2. downloads the `htdemucs_6s` model files (`tools/fetch_model.py`)
3. bundles the app, Python and the model with PyInstaller (`stamma.spec`)
4. runs a self-test of the built app (`Stamma.exe --selftest`)
5. builds `Stamma-Setup.exe` with [Inno Setup](https://jrsoftware.org/isinfo.php) (`installer/stamma.iss`), using the version from the release tag, and attaches it to the release. The file name never changes, so [releases/latest/download/Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe) always gives the newest version.

To build locally on Windows, run the same steps from a command prompt with Inno Setup 6 installed.

## Project layout

```
stamma.py                 user interface (PySide6 / Qt)
engine.py                 audio capture, AI separation and playback
assets/                   app icon
stamma.spec               PyInstaller build spec
installer/                Inno Setup script and Windows version info
tools/fetch_model.py      downloads the AI model for bundling
.github/workflows/        installer build and release
install.bat, Stamma.bat   run from source (with NVIDIA graphics card support)
requirements.txt          Python packages
docs/                     screenshot
```

## Credits

- [Demucs](https://github.com/adefossez/demucs) by Alexandre Défossez and Meta AI (MIT License): the music source separation model
- [VB-CABLE](https://vb-audio.com/Cable/) by VB-Audio: the virtual audio cable
- [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) (LGPL v3): the user interface
- [PyTorch](https://pytorch.org/), [python-sounddevice](https://github.com/spatialaudio/python-sounddevice) and [NumPy](https://numpy.org/)
- [PyInstaller](https://pyinstaller.org/) and [Inno Setup](https://jrsoftware.org/isinfo.php): the Windows app and installer

## Support

Stämma is free, open source and has no ads. If you find it useful, you can
[support me on Ko-fi](https://ko-fi.com/jonsolberg) ❤️

[![Support me on Ko-fi](https://img.shields.io/badge/Ko--fi-support%20me-FF5E5B?logo=ko-fi&logoColor=white)](https://ko-fi.com/jonsolberg)

## License

Copyright © 2026 Jon Solberg

This program is free software: you can redistribute it and/or modify it under the terms of the
GNU General Public License as published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without
even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
[GNU General Public License](LICENSE) for more details.
