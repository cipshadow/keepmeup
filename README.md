# KeepMeUp

KeepMeUp is a lightweight macOS menu bar app with two power modes: keep your
screen awake, or keep your Mac awake while letting the screen turn off. It
needs macOS 13 Ventura or later, and it runs on Intel and Apple Silicon Macs.

The second mode is the useful one — long downloads, builds, or renders finish
without the machine idle-sleeping, while the display still switches off instead
of burning for hours.

## Installing

1. Download the latest DMG from the
   [GitHub Releases page](https://github.com/cipshadow/keepmeup/releases).
   The file is named `KeepMeUp-<version>-universal2.dmg`.
2. Open the DMG and drag **KeepMeUp** into the **Applications** folder.
3. Open KeepMeUp. The first time, macOS says it can't verify the developer
   and will not open the app.

KeepMeUp is a free open-source app built by an indie developer, without a paid
Apple developer certificate, and the source is right here. You only need to
allow it once for each version you download.

**macOS 15 Sequoia and later:** go to **System Settings**, then
**Privacy & Security**. Scroll down and click **Open Anyway**, then confirm.

**Older macOS:** right-click the app in Applications and choose **Open**.

Prefer Terminal? Run this, then open the app as usual:

```bash
xattr -dr com.apple.quarantine /Applications/KeepMeUp.app
```

The released app includes Python and all dependencies. It keeps working after
you delete the DMG, and it does not need Homebrew or Python on the Mac.

### Build from source

Building needs Python 3.10 through 3.13. That requirement is only for people
building a release, never for people running the downloaded app.

```bash
git clone https://github.com/cipshadow/keepmeup.git
cd keepmeup
./install.sh
```

`install.sh` builds an app with PyInstaller and copies it to
`~/Applications/KeepMeUp.app`.

## Features

- Monochrome sun icon in the menu bar: outline when off, solid when the screen
  stays on, and outlined with a centre dot when the screen can turn off
- Two independent modes, click to toggle each on/off
- Custom timers that choose a temporary mode and what happens when it ends
- Uses native `caffeinate` and `pmset`, no kernel extensions or privileged helpers
- Self-contained universal app bundle for Intel and Apple Silicon Macs
- Minimal resource usage

## Requirements

- macOS 13 Ventura or later
- Intel or Apple Silicon Mac

## How to use

Launch the app and an outline sun appears in the menu bar. Click it for three
options:

- **Awake - screen on** — display and system both stay awake indefinitely.
  Icon becomes a solid filled sun.
- **Awake - screen off** — turns the display off immediately, even during
  video playback. The Mac stays awake. After you wake the display with input,
  it turns off again after a minute of inactivity unless an app holds a display
  wake request. Icon becomes an outlined sun with a centre dot.
- **Off** — both stopped. Icon returns to the outline sun.

Use the **Timer** submenu to select a temporary mode, a custom number of
minutes, and an end action. The menu bar shows the remaining time as
H:MM:SS or MM:SS until the timer ends or is cancelled. The end action can turn KeepMeUp off, switch to
screen-off mode, lock the Mac, shut down the Mac, or put it to sleep. **Sleep Mac**
ends the keep-awake session and puts the whole Mac to sleep. Choosing a mode
manually cancels an active timer and shows a notification. Timers reset after a
restart.

"Quit" stops the app.

## Auto-start on login

For a downloaded release, open **System Settings → General → Login Items** and
add KeepMeUp under **Open at Login**.

For a source checkout, you can instead install the included LaunchAgent:

```bash
./setup_autostart.sh
```

This adds the installed app to your login items. To disable it later:

```bash
launchctl unload ~/Library/LaunchAgents/com.local.keepmeup.plist
```

## Troubleshooting

**Nothing appears in the menu bar**

Check it's running, then check the logs:

```bash
pgrep -fl 'KeepMeUp.app/Contents/MacOS/KeepMeUp'
cat ~/.keepmeup_app.log
```

The app writes startup failures to `~/.keepmeup_app.log` and also surfaces
them as a dialog, so that log is the first place to look.

**macOS says it cannot verify the app**

That message is expected the first time you open a downloaded release. Follow
the steps in [Installing](#installing).

**The app crashes on launch**

The bundle is self-contained, so the usual fix is to rebuild it:

```bash
./install.sh
```

**Running the script directly (for development)**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 keepmeup_menu.py
```

## Project structure

```
keepmeup/
├── keepmeup_menu.py          # the menu bar app
├── install.sh                # builds and installs a PyInstaller app
├── scripts/build_release.sh  # creates the universal app, DMG, and checksum
├── requirements-build.txt    # PyInstaller build dependency
├── .github/workflows/release.yml # GitHub release automation
├── setup_autostart.sh        # registers the LaunchAgent
├── verify.sh                 # post-install sanity checks
├── com.local.keepmeup.plist  # LaunchAgent template
└── assets/
    ├── generate_icons.py     # regenerates the icon PNGs (needs Pillow)
    ├── icon_*.png            # menu bar icons, checked in so install needs no Pillow
    └── AppIcon.icns          # app bundle icon
```

## License

MIT — see [LICENSE](LICENSE).
