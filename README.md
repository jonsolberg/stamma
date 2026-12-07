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
- **Split guitar L / C / R** for bands with two guitarists: splits the guitar into left, centre and right by where it sits in the mix. The rhythm guitar is often double-tracked on the sides and the lead in the centre.
- **Split vocals Lead / Backing:** the lead vocal is nearly always in the centre of the mix and backing vocals on the sides, so the vocals can be split the same way
- **Original** button to compare with the unprocessed music
- **Works with any app** that plays sound: Spotify, YouTube in the browser, VLC, games
- **Shows what's happening during the delay:** when you press play, a countdown shows when the separated music will be heard. When you pause, it shows how much is still playing.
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

Stämma needs a few one-time settings in Windows, because the music has to go *through* Stämma instead of straight to your speakers. Follow the steps in order.

### 1. Install VB-CABLE (once)

Download VB-CABLE from [vb-audio.com/Cable](https://vb-audio.com/Cable/) and unzip it. Right-click `VBCABLE_Setup_x64.exe`, choose *Run as administrator*, then *Install Driver*. **Restart Windows.**

This adds two new sound devices: **CABLE Input** (where your music app plays to) and **CABLE Output** (where Stämma listens).

### 2. Install Stämma (once)

Download [Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe) (always the latest version) and run it. Windows may warn that the app is from an unknown publisher. Click *More info* and then *Run anyway*.

### 3. Send your music to the cable

1. **Start the music** in Spotify (or YouTube in the browser). An app only shows up in the volume mixer while it plays sound.
2. Click **Volume mixer** in Stämma, or open *Settings → System → Sound → Volume mixer*.
3. Under *Apps*, open your music app (click the arrow on its row) and set its **Output device** to **CABLE Input (VB-Audio Virtual Cable)**.
   - Choose *CABLE Input*, **not** *CABLE In 16ch*.
   - Spotify can be listed more than once (for example *Spotify* and *Spotify – Musik och poddar*). Set every row to CABLE Input.
4. **The music should now go silent.** That's correct: it now goes to the cable instead of your speakers. If you still hear it, close the music app and start it again.

Windows remembers this setting. Only the apps you send to the cable go through Stämma, and everything else keeps playing as normal.

### 4. Choose where Stämma plays

In Stämma:

- **Listen to:** **CABLE Output (VB-Audio Virtual …)**
- **Play on:** your headphones or speakers. Never the cable.

### 5. Start

1. Press **Start**. The first time, loading the AI model takes a few seconds.
2. After about 5 seconds the level meters start moving and the music comes back, a few seconds behind.
3. Press **All** to hear everything, then use **Solo** and **On/Off** to choose the parts. If every part is *Off*, you hear nothing.

### Bluetooth headphones: set another microphone

If you use Bluetooth headphones with a built-in microphone, set **Windows' input device** to something else. Use *Settings → System → Sound → Input*, and choose for example **CABLE Output** or your audio interface.

Otherwise the headphones switch to *call mode* whenever an app (Teams, for example) uses their microphone. In call mode the music goes silent and you hear your own microphone instead.

### Going back to normal

To listen without Stämma, set the music app's output back to **Standard** (*Default*) in the volume mixer.

### Uninstalling

Use *Settings → Apps → Installed apps → Stämma*. VB-CABLE is uninstalled by running its setup again and choosing *Remove Driver*.

## Usage

| Control | What it does |
|---|---|
| **Listen to** | Where the music comes from. Choose **CABLE Output (VB-Audio Virtual …)**. |
| **Play on** | Your speakers or headphones. Don't choose the cable here. |
| **Delay** | *Low* about 3 s, *Normal* about 5 s, *Safe* about 8 s. Shorter needs a faster computer. |
| **Quality** | *Standard*, or *High*: the AI runs twice on each block with slightly shifted copies, and the results are averaged. A little less bleed between the parts, but twice the work. Meant for the [graphics card version](#graphics-card-version-nvidia). |
| **Volume mixer** | Opens the Windows volume mixer, where you choose which apps play to the cable |
| **Start / Stop** | Starts or stops listening. The first start loads the AI model, which takes a few seconds. |
| **On / Off** | Turn Vocals, Bass, Keys, Guitar, Drums or Other on or off |
| Faders | Volume of each part (100 % = as in the original). Double-click to reset. |
| **Solo** | Hear only that part. Press again to hear everything. |
| **All / None** | Turn every part on or off |
| **Split guitar L / C / R** | Replaces the Guitar channel with three: **Guitar L**, **Guitar C** (centre) and **Guitar R**. See [Lead and rhythm guitar, lead and backing vocals](#lead-and-rhythm-guitar-lead-and-backing-vocals). |
| **Split vocals Lead / Backing** | Replaces the Vocals channel with **Lead vocal** (centre) and **Backing vocals** (sides). See [Lead and rhythm guitar, lead and backing vocals](#lead-and-rhythm-guitar-lead-and-backing-vocals). |
| **Original** | Play the unprocessed music, for comparison |

**Keyboard:** `1`–`9` turn the channels on and off from left to right – split channels get their own numbers, shown on each channel · `Shift`+`1`–`9` solo a channel · `A` all parts · `G` split guitar · `V` split vocals · `O` original · `Space` start/stop

Because of the delay, music you start is heard a few seconds later, and keeps playing for a few seconds after you pause. A message over the mixer shows what's going on: *Music detected – separating…* with a countdown, *Music stopped* while the last seconds play, or *Waiting for music…*.

The status line shows whether the graphics card or the processor is used and how hard it's working. If the load goes above about 90 %, choose a longer delay and press Start again.

## Lead and rhythm guitar, lead and backing vocals

<p align="center"><img src="docs/screenshot-split.png" width="860" alt="Stämma with the vocals split into Lead vocal and Backing vocals, and the guitar into Guitar L, Guitar C and Guitar R"></p>

No freely available AI model can tell a lead guitar from a rhythm guitar, so Stämma uses how the guitars are placed in the mix instead. After the AI has separated the guitar, **Split guitar L / C / R** divides it into:

- **Guitar C** – what is identical in both speakers, i.e. a guitar panned to the middle. Often the lead or a solo.
- **Guitar L** and **Guitar R** – everything else, on its own side. Hard-panned guitars, and rhythm guitars recorded twice (double-tracked) and panned left and right.

Try:

- **Solo Guitar C** to hear the lead.
- **Turn Guitar C off** to keep only the rhythm guitars and play the lead yourself.
- **Solo Guitar L or R** to hear what each guitarist plays when they are panned to opposite sides.

It works best on rock and metal mixes with two guitarists on opposite sides, or a rhythm guitar doubled left and right under a centred solo. It can't help when both guitars are in the middle, or on mono recordings. Anything the AI wrongly put in the guitar part (often keys) is split along with it.

### Lead and backing vocals

**Split vocals Lead / Backing** works the same way on the vocals. The lead vocal is nearly always in the centre of the mix, while backing vocals, harmonies and doubled vocals are usually spread to the sides:

- **Lead vocal** – the centre. Solo it to learn the melody, or turn it off to sing the lead over the backing vocals.
- **Backing vocals** – the sides. Solo it to hear the harmonies clearly.

Backing vocals that are mixed in the centre stay with the lead, and a wide reverb on the lead vocal partly ends up under Backing vocals.

## Tips

- **To learn a part, solo it.** To play along with a part, turn just that part off and play it yourself.
- **Keys** covers piano, organ and synths. Guitar and keys are the hardest parts to separate. Expect some bleed between them, especially with distorted guitars and pads.
- Higher-quality sources sound better. Set Spotify to *Very high* audio quality.
- Turn off Windows *Audio enhancements* for the CABLE devices if the sound is distorted.
- To route all sound through Stämma, set **CABLE Input** as the default output in Windows and choose your real speakers under *Play on*.

## Troubleshooting

| Problem | Fix |
|---|---|
| You still hear the music while Stämma is stopped | The music app isn't sending to the cable. Set its *Output device* to **CABLE Input** in the volume mixer (every row for that app), then restart the app. |
| You hear nothing after Start | Check the status line and the level meters. If every part shows *Off*, press **All**. If the status says no sound comes from the cable, the music isn't playing or its output isn't **CABLE Input**. |
| The level meters move but you hear nothing | *Play on* is the wrong device, or a device that is turned off. Press **Stop**, choose your headphones or speakers under *Play on* and press **Start**. |
| Bluetooth headphones go quiet and you hear your own microphone | The headphones have switched to call mode. Set Windows' input device to something other than the headphones (see [Bluetooth headphones](#bluetooth-headphones-set-another-microphone)), and turn the headphones off and on. |
| "A device ID has been used that is out of range" when you press Start | A device was turned on or off after Stämma started. Close Stämma and open it again. Version 1.0.1 and later find the devices again by themselves. |
| You hear the music twice | The music app still plays to your speakers as well. Set its output to **CABLE Input** only. |
| Sound stutters or skips | Choose a longer *Delay*. Close other heavy programs. |
| Load stays above 90 % even with the *Safe* delay | The computer is too slow for the processor version. With an NVIDIA graphics card, [build the graphics card version](#graphics-card-version-nvidia) to use the graphics card. |
| The app doesn't open, or shows an error | See the log in `%APPDATA%\Stamma\stamma.log`. |

Settings are saved in `%APPDATA%\Stamma\settings.json`.

## Graphics card version (NVIDIA)

The installer runs the AI model on the processor. With an NVIDIA graphics card, Stämma can use the card instead. It separates just as well, but much faster, which allows the *Low* delay and the *High* quality setting. The graphics card version can't be offered as a download, because PyTorch with CUDA is over 3 GB, so you build it on your own computer:

1. Install [Python](https://www.python.org/downloads/) 3.10 or newer (tick *Add python.exe to PATH*) and the latest NVIDIA driver.
2. Download this repo (*Code → Download ZIP*) and unzip it, or clone it.
3. Run **`build-gpu.bat`**. It installs PyTorch with CUDA support, downloads the AI model, builds the app, tests it on the graphics card and installs it in `%LOCALAPPDATA%\Programs\Stamma GPU` with a **Stamma GPU** shortcut in the Start menu. The first build downloads about 3 GB and takes 10–20 minutes.
4. Start **Stamma GPU**. The status line says *Separating on the graphics card*.

To update, download the latest code and run `build-gpu.bat` again. It uses the same settings as the normal version.

You can also run it straight from the source code: run `install.bat` once, then start the app with `Stamma.bat`.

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
build-gpu.bat             builds and installs the NVIDIA graphics card version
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
