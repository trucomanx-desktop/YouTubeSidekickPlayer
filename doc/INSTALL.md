# youtube-sidekick-player

A discreet YouTube player with a simple video queue, made to keep you watching while you work.


## Install from PYPI

The homepage in pipy is https://pypi.org/project/youtube_sidekick_player/

```bash
pip install --upgrade youtube_sidekick_player
```

or (recommended for desktop applications)

```bash
pipx install youtube_sidekick_player
```


Using:

```bash
youtube-sidekick-player
```

If you would like the program to initialize at the start of the Linux session, use `youtube-sidekick-player --autostart`.

## Install from source
Installing `youtube-sidekick-player` program

```bash
git clone https://github.com/trucomanx-desktop/YouTubeSidekickPlayer.git
cd YouTubeSidekickPlayer
pip install -r requirements.txt
cd src
python -m build
pip install dist/youtube_sidekick_player-*.tar.gz
```
Using:

```bash
youtube-sidekick-player
```

## Uninstall

```bash
pip uninstall youtube_sidekick_player
```
