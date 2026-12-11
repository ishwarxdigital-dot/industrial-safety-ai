# GitHub guide: put the project on GitHub and run it from a fresh clone

Repo: https://github.com/sumansingh11806-web/industrial-safety-ai

Three people push to one repo (Suman = dashboard/copilot, Shradha = YOLO, Priyanshu = ESP32 + integration).
Follow the steps in order. Anything in `code blocks` is typed in PowerShell.

## A. One-time: install the tools
1. Install **Git for Windows**: https://git-scm.com/download/win (click Next on everything).
2. Install **Python 3.12** from the Microsoft Store.
3. Close and re-open PowerShell, then check:
   `git --version` and `python --version` both print a version.
4. Tell Git who you are (once):
   ```
   git config --global user.name "Priyanshu Kumar"
   git config --global user.email "your-email@example.com"
   ```
5. You need a GitHub account that Suman has added as a **collaborator** (Repo > Settings > Collaborators),
   otherwise `git push` is refused.

## B. Get the repo on your laptop (clone)
```
cd C:\Users\white\Downloads
git clone https://github.com/sumansingh11806-web/industrial-safety-ai.git
cd industrial-safety-ai
```
The first `git push` asks you to sign in to GitHub in a browser window. Do that once.

## C. Put the new code into the repo and push it
1. Extract `industrial-safety-ai-FINAL.zip` to a temporary folder.
2. Copy EVERYTHING from that folder into the cloned `industrial-safety-ai` folder (replace files when asked).
   Do **not** copy a `.env` file. Never push `.env`: it holds the Gemini key. (`.gitignore` already blocks it.)
3. Put Shradha's trained model at `models\ppe.pt` (copy her `best.pt` and rename it). It is a few MB, so it is fine on GitHub.
4. Check what will be uploaded:
   ```
   git status
   ```
   You should see new/changed files and NO `.env`, NO `.db`, NO `live_state.json`.
5. Save and upload:
   ```
   git add -A
   git commit -m "Add live dashboard, ESP32 integration, posture detection"
   git pull --rebase origin main
   git push origin main
   ```
   If `git pull` says there are conflicts, do not panic: tell Suman, or run `git status` and send a screenshot.
6. Open the repo page in the browser and refresh. The files should be there.

## D. Run it on any laptop from the clone (what a teammate or the examiner does)
```
cd C:\Users\white\Downloads\industrial-safety-ai
setup_windows.bat
```
It creates the Python environment (`C:\sv`), installs the packages, and creates `.env`. Then:
1. Open `.env` in Notepad and paste the Gemini key: `GEMINI_API_KEY=...`
2. Plug in the ESP32. Close Arduino IDE. Find the COM port in Device Manager > Ports (for example COM6).
3. Open `start_all.bat` in Notepad, set `PORT=COM6` to your port, save.
4. Double-click `start_all.bat`. Two windows open: sensors and dashboard.
5. The browser page http://localhost:8765 is the dashboard.

Without the ESP32 the dashboard still opens (it says "Waiting for live data").
Without a webcam, set `CAMERA_FLAG=--no-camera` in `start_all.bat`.

## E. Daily teamwork habit
```
git pull origin main          # get the others' latest work BEFORE you start
...edit...
git add -A
git commit -m "what you changed"
git push origin main
```
- Each person edits their own files: Shradha `data/yolo_interface.py` and `combined_safety.py`;
  Suman `dashboard.py`, `copilot/`, `database/`; Priyanshu `firmware/`, `sensors/`, `run_live.py`, `live_dashboard.py`, `web/`.
- If `git push` says "rejected", run `git pull --rebase origin main` and push again.

## F. "localhost" explained
`localhost` means "this laptop". The dashboard is a small web server that runs on your laptop at
port 8765, so `http://localhost:8765` only works on the laptop that runs `live_dashboard.py`.
To show it on a phone on the same Wi-Fi: `python live_dashboard.py --host 0.0.0.0`, then open
`http://<laptop-ip>:8765` on the phone (find the IP with `ipconfig`). The dashboard is not on the
internet; GitHub only stores the code, it does not run it.

## G. Common problems
| Message | Fix |
|---|---|
| `Access is denied` / `could not open port` | Close Arduino IDE (Serial Monitor) and any old run_live window. |
| Dashboard says Offline | `run_live.py` is not running or crashed: look at window 1. |
| Camera `no camera frame` | Close Chrome/Teams/Zoom/Camera app; Windows Settings > Privacy > Camera. |
| `pip` long path error | Use `setup_windows.bat` (venv at `C:\sv`). |
| `git push` rejected | `git pull --rebase origin main`, then push again. |
| Gemini answers "not configured" | Put the key in `.env` (not `.env.example`) and restart `live_dashboard.py`. |
