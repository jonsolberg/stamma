<p align="center"><img src="assets/icon.png" width="112" alt="Stämma icon"></p>

# Stämma

**Hear each instrument in any song on your PC.** Stämma splits the music from Spotify, YouTube or any other app into vocals, bass, keys, guitar, drums and "other" with AI, and you choose what you hear. Learn a bass line, play drums without the drums, or sing without the singer.

*Stämma* is Swedish for one part in a piece of music, as in *basstämma* (the bass part).

<p align="center"><img src="docs/screenshot.png" width="720" alt="Stämma: six mixer channels for vocals, bass, keys, guitar, drums and other"></p>

> **[Download Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe)** – Windows 10/11, 64-bit. Python and the AI model are included.

## Features

- A mixer channel for each part, with level meter, volume, on/off and solo
- **Split vocals** into lead (centre) and backing vocals (sides)
- **Split guitar** into left, centre and right – often rhythm guitars on the sides, the lead in the centre
- **Click track** that follows the song: the tempo and beat are found from the drums, or set by typing a BPM or tapping
- **Original** button to compare with the unprocessed music
- **Record** the mix and/or each part as WAV, FLAC or MP3, with a project for Ableton Live, Reaper or DAWproject (Cubase, Studio One, Bitwig). **Auto** records a whole set by itself: one recording per song, named after the song and its BPM and sorted by album. Each song can also be saved as one zip for the phone.
- **Open…** plays a saved song through the mixer, or splits a music file (WAV, FLAC, MP3) into parts without playing it – named from its tags and folder.
- **Stämma Player** for Android plays saved songs with a mixer – volume, mute and solo per part, A–B loop and slower speed – to practise along. Side B can open them too.
- Runs on the processor, or much faster on an NVIDIA graphics card ([graphics card version](#graphics-card-version-nvidia))

The AI ([Demucs](https://github.com/adefossez/demucs), model `htdemucs_6s`) needs to hear a little ahead, so **the sound is 3–8 seconds behind the music**. A message over the mixer shows when music is about to start or stop.

## Installation

**Android player:** [StammaPlayer.apk](https://github.com/jonsolberg/stamma/releases/latest/download/StammaPlayer.apk) – open a song folder, an album folder, the part files or a zip (also from Google Drive).


1. **Install [VB-CABLE](https://vb-audio.com/Cable/)** (free): unzip, right-click `VBCABLE_Setup_x64.exe` → *Run as administrator* → *Install Driver*. Restart Windows.
2. **Install Stämma** with [Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe). If Windows warns about an unknown publisher, click *More info* → *Run anyway*.
3. **Send your music to the cable:** start the music, click **Volume mixer** in Stämma, and set your music app's *Output device* to **CABLE Input (VB-Audio Virtual Cable)** – not *CABLE In 16ch*, and on every row if the app is listed twice. The music goes silent; restart the app if it doesn't.
4. In Stämma, set **Listen to** to *CABLE Output* and **Play on** to your headphones or speakers, then press **Start**.

To listen normally again, set the music app's output back to *Default*.

**Bluetooth headphones:** set Windows' input device (*Settings → System → Sound*) to something other than the headphones. Otherwise they switch to call mode when an app uses their microphone, and the music goes silent.

## Usage

| Control | What it does |
|---|---|
| **On / Off**, **Solo**, fader | Turn a part on or off, hear only that part, set its volume (double-click: 100 %) |
| **All / None** | Turn every part on or off |
| **Split guitar / Split vocals** | Replace the channel with Guitar L, C, R or Lead vocal, Backing vocals |
| **Click** | A click on every beat, with a light that flashes on the beat. *Auto tempo* finds the tempo from the drums, bass and other instruments (the click starts once it has settled) and follows the drummer; type a BPM, **Tap** along (`T`) or use **½×** / **2×** if it picked half or double (Auto tempo keeps that for the song) |
| **Original** | Play the unprocessed music |
| **Record** | When you stop, name it and choose what to keep. Saved in *Music\\Stämma* (**Recordings** opens the folder) |
| **Delay** | Low (3 s), Normal (5 s) or Safe (8 s) – shorter needs a faster computer |
| **Quality** | High runs the AI twice per block for a little less bleed – for the graphics card version |

**Keyboard:** `1`–`9` turn channels on and off from left to right (the number is shown on each channel) · `Shift`+number solo · `A` all · `G` split guitar · `V` split vocals · `C` click · `T` tap tempo · `O` original · `R` record · `Space` start/stop

The splits use where the sound sits in the stereo mix, so they work best on mixes with the lead in the centre and other parts on the sides, and not at all on mono recordings. Guitar and keys are the hardest parts for the AI and can bleed into each other.

## Troubleshooting

| Problem | Fix |
|---|---|
| You hear the music while Stämma is stopped | The music app isn't sending to **CABLE Input** – see step 3 above. |
| Silent after Start | Press **All** (every part may be off), check *Play on*, and check that music is playing. |
| Sound stutters | Choose a longer *Delay*. |
| Something else | See the log in `%APPDATA%\Stamma\stamma.log`. |

## Graphics card version (NVIDIA)

The PyTorch libraries for graphics cards are too large for a download, so you build this version on your own PC: download this repo (*Code → Download ZIP*), unzip it and run **`build-gpu.bat`**. It installs Python if needed, builds and tests the app and adds **Stamma GPU** to the Start menu. The first build downloads about 3 GB.

## Building

GitHub Actions ([build.yml](.github/workflows/build.yml)) builds the installer with PyInstaller and Inno Setup on every push, and attaches `Stamma-Setup.exe` to each published release. To run from source, use `install.bat` and `Stamma.bat`.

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
