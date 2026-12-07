# Stämma

**Hear each instrument in any song on your PC.** Stämma listens to the music playing on your Windows computer (Spotify, YouTube or any other app). It splits the music into vocals, bass, keys, guitar, drums and "other" with an AI model, and you choose which parts you hear.

Use it to learn a bass line, hear what the keyboard player is doing under the guitars, practise drums without the original drums, or sing along without the lead vocal.

*Stämma* is Swedish for a single part in a piece of music, as in *basstämma* (the bass part) or *sångstämma* (the vocal part).

## Features

- **Six parts:** Vocals, Bass, Keys, Guitar, Drums and Other
- **Turn any part on or off** with one click, or with keys 1–6
- **Solo** a single part. Press Solo again to bring all parts back.
- **Volume slider for each part** (0–150 %), so you can bring the bass forward without losing the rest
- **Original** button to compare with the unprocessed music
- **Works with any app** that plays sound: Spotify, YouTube in the browser, VLC, games
- **Smooth changes.** Parts fade in and out when you toggle them, with no clicks, and changes are heard at once.
- **Uses your graphics card** (NVIDIA) when there is one, otherwise the processor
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

- Windows 10 or 11
- [Python](https://www.python.org/downloads/) 3.10 or newer (tick *Add python.exe to PATH* when installing)
- [VB-CABLE Virtual Audio Device](https://vb-audio.com/Cable/) (free)
- An NVIDIA graphics card is recommended. A modern processor with 6 or more cores also works with the *Normal* or *Safe* delay.
- About 3 GB of disk space (PyTorch and the AI model)

## Installation

1. **Install VB-CABLE.** Download it from [vb-audio.com/Cable](https://vb-audio.com/Cable/), unzip it, right-click `VBCABLE_Setup_x64.exe`, choose *Run as administrator*, then *Install Driver*. Restart Windows.
2. **Download Stämma.** Click *Code* → *Download ZIP* on this page and unzip it, or clone the repo.
3. **Run `install.bat`.** It creates a private Python environment in the `.venv` folder and installs PyTorch (with CUDA if you have an NVIDIA card), Demucs and the audio libraries. It then downloads the AI model. This takes a few minutes the first time.
4. **Send your music to the cable.** Open *Settings → System → Sound → Volume mixer*, start Spotify (or the browser), and set its *Output device* to **CABLE Input (VB-Audio Virtual Cable)**. Only that app goes through Stämma, and everything else keeps playing as normal.
5. **Start `Stamma.bat`.**

## Usage

| Control | What it does |
|---|---|
| **Listen to** | Where the music comes from. Choose **CABLE Output (VB-Audio Virtual …)**. |
| **Play on** | Your speakers or headphones. Don't choose the cable here. |
| **Delay** | *Low* about 3 s, *Normal* about 5 s, *Safe* about 8 s. Shorter needs a faster computer. |
| **Start / Stop** | Starts or stops listening. The first start loads the AI model, which takes a few seconds. |
| Part buttons | Turn Vocals, Bass, Keys, Guitar, Drums or Other on or off |
| Sliders | Volume of each part (100 % = as in the original) |
| **Solo** | Hear only that part. Press again to hear everything. |
| **All / None** | Turn every part on or off |
| **Original** | Play the unprocessed music, for comparison |

**Keyboard:** `1`–`6` toggle the parts in the order shown · `A` all parts · `O` original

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
| "Separating on the processor" although you have an NVIDIA card | Update the NVIDIA driver, delete the `.venv` folder and run `install.bat` again. |
| Nothing happens when you start `Stamma.bat` | See the log in `%APPDATA%\Stamma\stamma.log`. |
| You hear the music twice | The music app still plays to your speakers as well. Set its output to **CABLE Input** only. |

Settings are saved in `%APPDATA%\Stamma\settings.json`.

## Project layout

```
stamma.py          the app: audio capture, separation engine and user interface
install.bat        sets up Python, PyTorch, Demucs and the AI model
Stamma.bat         starts the app without a console window
requirements.txt   Python packages
```

## Credits

- [Demucs](https://github.com/adefossez/demucs) by Alexandre Défossez and Meta AI (MIT License): the music source separation model
- [VB-CABLE](https://vb-audio.com/Cable/) by VB-Audio: the virtual audio cable
- [PyTorch](https://pytorch.org/), [python-sounddevice](https://github.com/spatialaudio/python-sounddevice) and [NumPy](https://numpy.org/)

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
