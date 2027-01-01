<p align="center"><img src="assets/icon.png" width="112" alt="Stämma icon"></p>

# Stämma

**Hear each instrument in any song on your PC – then practise with them on your phone.** AI splits the music into vocals, bass, keys, guitar, drums and other, and you choose what you hear.

*Stämma* is Swedish for one part in a piece of music, as in *basstämma* (the bass part).

<p align="center"><img src="docs/screenshot-song.png" width="418" alt="Stämma on Windows: a channel per part, and the chords with a capo"> <img src="docs/chord-sheet.png" width="326" alt="The chord sheet: the song bar by bar, the shapes to play with a capo, and scales to solo with"> <img src="docs/android-mixer.png" width="131" alt="Stämma Player on Android"></p>

> **Download:** **[Windows](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe)** (10/11, 64-bit) · **[Windows with an NVIDIA graphics card](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-GPU-source.zip)** ([built at home](#windows-nvidia-graphics-card)) · **[Ubuntu](https://github.com/jonsolberg/stamma/releases/latest/download/stamma_amd64.deb)** (22.04 or later) · **[Stämma Player for Android](https://github.com/jonsolberg/stamma/releases/latest/download/StammaPlayer.apk)** (8 or later)

## Features

- **Listen** to Spotify, YouTube or any app and hear it split as it plays, a few seconds behind
- **Mixer:** volume, on/off and solo per part; lead and backing vocals, guitar left/centre/right
- **Chords** found before you hear them: the chord now and next with its guitar or piano shape, the key and the circle of fifths
- **Capo** where it turns barre chords into open ones – B♭ with capo 3 is played as G
- **Chord sheet:** the song bar by bar with its parts (verse, chorus …), and scales to solo with on the guitar neck
- **Voice** that says the next chord and counts down to it – English or Swedish, female or male
- **Click** that follows the band, or tap or type a BPM
- **Lead sheet** with the lyrics as PDF, MusicXML, Guitar Pro or ChordPro – written by itself when a song is saved
- **Record** each song as WAV, FLAC or MP3, with the click and the voice if you like, and a project for Ableton Live, Reaper or Cubase/Studio One/Bitwig
- **Split a music file** without playing it
- **Practise on the phone** in Stämma Player (mute, solo, loop, slow down, with the chords) or [Side B](https://github.com/jonsolberg/Side-B)
- Runs on the processor, or faster on an NVIDIA graphics card ([see below](#windows-nvidia-graphics-card))

## Installation

#### Windows

1. Install [VB-CABLE](https://vb-audio.com/Cable/) (free): unzip, right-click `VBCABLE_Setup_x64.exe` → *Run as administrator* → *Install Driver*, and restart Windows.
2. Install Stämma with [Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe). If Windows warns, click *More info* → *Run anyway*.
3. Play music, click **Volume mixer** in Stämma and set the music app's output to **CABLE Input (VB-Audio Virtual Cable)**.
4. Set **Listen to** to *CABLE Output* and **Play on** to your headphones, then press **Start**.

To listen normally again, set the app's output back to *Default*. With Bluetooth headphones, set Windows' input device to something else, or they switch to call mode.

#### Windows, NVIDIA graphics card

Faster, with better quality, and it finds the parts of a song (verse, chorus, bridge…) from the sound with [SongFormer](https://github.com/ASLP-lab/SongFormer). Too large to download ready-made, so you build it yourself:

1. Install VB-CABLE as above, and an up-to-date NVIDIA driver. The build installs Python if it's missing.
2. Download [Stamma-GPU-source.zip](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-GPU-source.zip), unzip it and run **`build-gpu.bat`**. The first build downloads about 3 GB; it adds **Stamma GPU** to the Start menu.
3. Set it up as in steps 3–4 above. The SongFormer model (2.7 GB) is downloaded the first time it's used.

#### Ubuntu

1. Download [stamma_amd64.deb](https://github.com/jonsolberg/stamma/releases/latest/download/stamma_amd64.deb) and install it with `sudo apt install ./stamma_amd64.deb`.
2. Play music, pick the app under **Listen to** and press **Start**. No cable needed.

#### Android

1. Install [StammaPlayer.apk](https://github.com/jonsolberg/stamma/releases/latest/download/StammaPlayer.apk).
2. Open a song folder, album folder or zip (in Stämma, save with *Also as one .zip*).
3. Tap a chord to play from it, long-press it to repeat it.

With a Garmin watch, the tempo goes to [Tactus](https://github.com/jonsolberg/tactus).

## Usage

| Control | What it does |
|---|---|
| **On / Off**, **Solo**, fader | Turn a part on or off, hear only it, set its volume (double-click: 100 %) |
| **Split guitar / vocals** | Guitar L, C, R or Lead and Backing vocals – works best when the lead is in the centre |
| **Click** | *Auto tempo* finds the beat; type a BPM, **Tap** or use **½×** / **2×** |
| **Voice** | Says the next chord before it comes; female or male, English or Swedish, *Quiet*, *Normal* or *Chatty* |
| **Chords** | Click a chord in a saved song to play from there. **I – IV – V**: numbers in the key. **Simplify**: without the quick chords in between. **Capo**: open chords instead of barre chords, with a capo where it helps. **Guitar / Piano**: which shapes show (on the piano, blue is the bass note) |
| **Sheet** | The song bar by bar with its parts, the chord shapes and scales on the guitar neck. **Export…** saves it as PDF, MusicXML, Guitar Pro or ChordPro, with lyrics from [LRCLIB](https://lrclib.net); the chords are checked first |
| **Original** | The unprocessed music |
| **Record** | Name it and choose what to keep when you stop – the click and the voice too, and the lead sheet. Saved in *Music\\Stämma* |
| **Open…** | Play a saved song, or split a music file |
| **Delay** | 3, 5, 8 or 15 s – shorter needs a faster computer; longer shows the chords earlier |
| **Quality** | High: a little less bleed, for the graphics card version |

**Keyboard:** `1`–`9` channels · `Shift`+number solo · `A` all · `G` / `V` split guitar / vocals · `C` click · `K` chords · `T` tap · `O` original · `R` record · `Space` start/stop · `F1` help

## Troubleshooting

| Problem | Fix |
|---|---|
| You hear the music while Stämma is stopped | The music app isn't sending to **CABLE Input** (step 3). |
| Silent after Start | Press **All** (every part may be off), check *Play on*, and check that music is playing. |
| Sound stutters | Choose a longer *Delay*. |
| The voice says few chords | Choose a longer *Delay*: the chords must be found before they are said. |
| Something else | See the log in `%APPDATA%\Stamma\stamma.log`. |

## Building

GitHub Actions builds the Windows installer, the Ubuntu package and the Android player on every push. To run from source on Windows, use `install.bat` and `Stamma.bat`.

## Credits

- [Demucs](https://github.com/adefossez/demucs) by Alexandre Défossez and Meta AI (MIT License): the music source separation model
- [ChordNet](https://github.com/music-x-lab/ISMIR2019-Large-Vocabulary-Chord-Recognition) by Junyan Jiang, Ke Chen, Wei Li and Gus Xia, packaged as [lv-chordia](https://pypi.org/project/lv-chordia/) (MIT License): the chord recognition model; [librosa](https://librosa.org/) (ISC License)
- [Beat This!](https://github.com/CPJKU/beat_this) by Francesco Foscarin, Jan Schlüter and Gerhard Widmer, JKU Linz (MIT License): the beat tracking model for the click
- [VB-CABLE](https://vb-audio.com/Cable/) by VB-Audio: the virtual audio cable
- [Qt for Python (PySide6)](https://doc.qt.io/qtforpython-6/) (LGPL v3): the user interface
- [SongFormer](https://github.com/ASLP-lab/SongFormer) by ASLP-lab (CC BY 4.0), with [MuQ](https://github.com/tencent-ailab/MuQ) by Tencent AI Lab (CC BY-NC 4.0) and [MusicFM](https://github.com/minzwon/musicfm): the parts of the song, in the graphics card version
- [Piper](https://github.com/rhasspy/piper) voices (MIT): the voice that says the chords; [LRCLIB](https://lrclib.net): lyrics for the export
- [Bravura](https://github.com/steinbergmedia/bravura) by Steinberg (SIL OFL 1.1): music symbols in the PDF; [PyGuitarPro](https://github.com/Perlence/PyGuitarPro) (LGPL v3): Guitar Pro files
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

Additional permission under GNU GPL version 3 section 7: if you modify this program, or any covered
work, by linking or combining it with the Garmin Connect IQ Mobile SDK (or a modified version of that
library), containing parts covered by the terms of the Connect IQ SDK license, the licensors of this
program grant you additional permission to convey the resulting work.
