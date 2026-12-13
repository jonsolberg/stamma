<p align="center"><img src="assets/icon.png" width="112" alt="Stämma icon"></p>

# Stämma

**Hear every instrument in any song – then practise with them on your phone.** Stämma uses AI to split music into vocals, bass, keys, guitar, drums and the rest, and you choose what you hear: learn the bass line, drum along without the drummer, or sing without the singer.

*Stämma* is Swedish for one part in a piece of music, as in *basstämma* (the bass part).

<p align="center"><img src="docs/screenshot.png" width="560" alt="Stämma on Windows: a mixer channel per part, and the chords"> <img src="docs/android-mixer.png" width="160" alt="Stämma Player on Android"></p>

1. **Listen** – play Spotify, YouTube or any app on your PC and hear it split as it plays, with a click that follows the band and the chords as they come.
2. **Save** – keep the mix and every part, named after the song with its BPM and sorted by album, plus a project for Ableton Live, Reaper or Cubase/Studio One/Bitwig. A music file can be split without playing it.
3. **Practise** – play the parts in Stämma on the PC or in **Stämma Player** on your phone: mute, solo, loop and slow down. Or open them in **[Side B](https://github.com/jonsolberg/Side-B)**, my Android portastudio, and record your own part on top.

> **Download:** **[Stämma for Windows](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe)** (Windows 10/11, 64-bit) · **[Stämma for Ubuntu](https://github.com/jonsolberg/stamma/releases/latest/download/stamma_amd64.deb)** (22.04 or later) · **[Stämma Player for Android](https://github.com/jonsolberg/stamma/releases/latest/download/StammaPlayer.apk)** (Android 8 or later)

## Features

- A mixer channel per part with meter, volume, on/off and solo; **Split vocals** (lead / backing) and **Split guitar** (left / centre / right)
- **Click** that finds the tempo from the band, or tap or type a BPM; **Original** to compare
- **Record** as WAV, FLAC or MP3 (a progress bar shows while it saves); **Auto** records a whole set, one song at a time; a zip per song for the phone ([Stämma Player](#installation) or [Side B](https://github.com/jonsolberg/Side-B))
- **Chords**: the chord now and next, the key, and the chords along the bars – live, or found with AI for saved songs
- **Open…** plays a saved song, or splits a music file into parts
- Runs on the processor, or much faster on an NVIDIA graphics card ([graphics card version](#graphics-card-version-nvidia))

The AI ([Demucs](https://github.com/adefossez/demucs), `htdemucs_6s`) needs to hear a little ahead, so **live sound is 3–8 seconds behind the music**.

<p align="center"><img src="docs/screenshot-song.png" width="440" alt="Playing a saved song, with its chords and a key change"> <img src="docs/save-dialog.png" width="280" alt="Saving a recording"></p>

## Installation

1. **Install [VB-CABLE](https://vb-audio.com/Cable/)** (free): unzip, right-click `VBCABLE_Setup_x64.exe` → *Run as administrator* → *Install Driver*. Restart Windows.
2. **Install Stämma** with [Stamma-Setup.exe](https://github.com/jonsolberg/stamma/releases/latest/download/Stamma-Setup.exe). If Windows warns about an unknown publisher, click *More info* → *Run anyway*.
3. **Send your music to the cable:** start the music, click **Volume mixer** in Stämma, and set your music app's *Output device* to **CABLE Input (VB-Audio Virtual Cable)** – not *CABLE In 16ch*, and on every row if the app is listed twice. The music goes silent; restart the app if it doesn't.
4. In Stämma, set **Listen to** to *CABLE Output* and **Play on** to your headphones or speakers, then press **Start**.

To listen normally again, set the music app's output back to *Default*.

**Ubuntu (22.04 or later):** no cable needed. Download [stamma_amd64.deb](https://github.com/jonsolberg/stamma/releases/latest/download/stamma_amd64.deb) and install it with `sudo apt install ./stamma_amd64.deb`. In Stämma, pick the app under **Listen to** (it shows the apps playing sound) and your speakers or headphones under **Play on**, then press **Start**. Stämma moves the app's sound to itself while it listens and back when you stop. Runs on the processor.

**Android:** install [StammaPlayer.apk](https://github.com/jonsolberg/stamma/releases/latest/download/StammaPlayer.apk) (allow installing from your browser or file app), then open a song folder, an album folder, the part files or a zip – also from Google Drive. Save songs with *Also as one .zip* to send them easily. With a Garmin watch, the song's tempo and play/stop go to [Tactus](https://github.com/jonsolberg/tactus), so you feel the beat on your wrist.

**Bluetooth headphones:** set Windows' input device (*Settings → System → Sound*) to something other than the headphones. Otherwise they switch to call mode when an app uses their microphone, and the music goes silent.

## Usage

| Control | What it does |
|---|---|
| **On / Off**, **Solo**, fader | Turn a part on or off, hear only that part, set its volume (double-click: 100 %) |
| **All / None** | Turn every part on or off |
| **Split guitar / Split vocals** | Replace the channel with Guitar L, C, R or Lead vocal, Backing vocals |
| **Click** | A click on every beat, with a light that flashes on the beat. *Auto tempo* finds the tempo from the drums, bass and other instruments (the click starts once it has settled) and follows the drummer; type a BPM, **Tap** along (`T`) or use **½×** / **2×** if it picked half or double (Auto tempo keeps that for the song) |
| **Chords** | Shows the chord you hear, the next one and the key. Live, Stämma finds the chords from the bass and the chord instruments before you hear them. For a saved song, an AI model finds them (and key changes) the first time you play it and saves them in `chords.json`. Click a chord to play from there; **I – IV – V** shows the chords as numbers in the key |
| **Original** | Play the unprocessed music |
| **Record** | When you stop, name it and choose what to keep. Saved in *Music\\Stämma* (**Recordings** opens the folder) |
| **Delay** | Low (3 s), Normal (5 s) or Safe (8 s) – shorter needs a faster computer |
| **Quality** | High runs the AI twice per block for a little less bleed – for the graphics card version |

**Keyboard:** `1`–`9` turn channels on and off from left to right (the number is shown on each channel) · `Shift`+number solo · `A` all · `G` split guitar · `V` split vocals · `C` click · `K` chords · `T` tap tempo · `O` original · `R` record · `Space` start/stop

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
- [ChordNet](https://github.com/music-x-lab/ISMIR2019-Large-Vocabulary-Chord-Recognition) by Junyan Jiang, Ke Chen, Wei Li and Gus Xia, packaged as [lv-chordia](https://pypi.org/project/lv-chordia/) (MIT License): the chord recognition model; [librosa](https://librosa.org/) (ISC License)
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

Additional permission under GNU GPL version 3 section 7: if you modify this program, or any covered
work, by linking or combining it with the Garmin Connect IQ Mobile SDK (or a modified version of that
library), containing parts covered by the terms of the Connect IQ SDK license, the licensors of this
program grant you additional permission to convey the resulting work.
