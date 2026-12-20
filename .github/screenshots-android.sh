#!/bin/bash
# Runs inside the emulator job: installs the debug APK and takes the README screenshots.
set -x
PKG=se.jonsolberg.stamma.player
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
adb shell settings put global sysui_demo_allowed 1
adb shell am broadcast -a com.android.systemui.demo -e command enter
adb shell am broadcast -a com.android.systemui.demo -e command clock -e hhmm 1200
adb shell am broadcast -a com.android.systemui.demo -e command notifications -e visible false
adb shell am broadcast -a com.android.systemui.demo -e command battery -e level 100 -e plugged false
adb shell am broadcast -a com.android.systemui.demo -e command network -e wifi show -e level 4 -e mobile hide
adb shell settings put global hide_error_dialogs 1
adb shell cmd uimode night yes
sleep 45
adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS
mkdir -p docs
for shot in mixer songs empty sheet scales; do
  adb shell am start -S -W -n $PKG/.MainActivity --ez demo true --es shot $shot
  sleep 75
  adb shell am broadcast -a android.intent.action.CLOSE_SYSTEM_DIALOGS >/dev/null
  adb exec-out screencap -p > docs/android-$shot.png
done
# the piano: guitar and piano shapes on the main screen and the chord sheet
adb shell am start -S -W -n $PKG/.MainActivity --ez demo true --es shot sheet --es instrument both
sleep 75
adb exec-out screencap -p > docs/android-piano.png
adb shell am start -S -W -n $PKG/.MainActivity --ez demo true --es shot mixer --es instrument piano
sleep 75
adb exec-out screencap -p > docs/android-piano-main.png
adb shell am start -S -W -n $PKG/.MainActivity --ez demo true --es shot mixer --es instrument guitar
sleep 20
# switching pages on the chord sheet must be quick: tap Scales, then Chords, a second apart
adb shell am start -S -W -n $PKG/.MainActivity --ez demo true --es shot sheet
sleep 60
adb shell input tap 853 214; sleep 1
adb exec-out screencap -p > docs/android-switch-scales.png
adb shell input tap 722 214; sleep 1
adb exec-out screencap -p > docs/android-switch-chords.png
# plain start, as from the launcher, in both themes
adb shell am start -S -W -n $PKG/.MainActivity; sleep 20
adb shell cmd uimode night no; sleep 10
adb shell am start -S -W -n $PKG/.MainActivity; sleep 20
adb exec-out screencap -p > docs/android-light.png
adb logcat -d -s AndroidRuntime:E > docs/android-crash.log || true
ls -la docs
