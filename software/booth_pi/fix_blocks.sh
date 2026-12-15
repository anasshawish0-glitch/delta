#!/bin/bash
# Fix blocks (desktop icon): stops the booth, plays the build by hand so a block can be stopped
# with Enter and nudged (arrows, o / c), then starts the booth again. Ctrl+C folds the arm and finishes.
trap 'true' INT          # Ctrl+C reaches the arm program (it folds the arm) and this script still goes on
echo "== Stopping the booth"
sudo systemctl stop booth
cd ~/booth || exit 1
read -r -p "Put ALL blocks in storage, then press Enter to start. "
echo "== Enter = stop and adjust a block (arrows, o / c), Enter again = go on. Ctrl+C = finish."
~/lerobot-venv/bin/python booth_replay.py --build build131 --unbuild build132
echo "== Starting the booth again"
sudo systemctl start booth
read -r -p "Done. Press Enter to close this window. "
