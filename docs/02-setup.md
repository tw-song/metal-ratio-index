# 2. Setup and running

## Where the project lives
In a folder called `metal-ratio-index`, anywhere you like. Run the commands below from there.

## One-time setup
Open a terminal (in VS Code: **Ctrl + `**) and run:

```bash
cd metal-ratio-index                         # go into the project folder
python3 -m venv .venv                        # create the virtual environment (skip if .venv exists)
source .venv/bin/activate                    # switch it on; your prompt now starts with (.venv)
pip install -r requirements.txt              # install every library on the list
```

### What is a virtual environment?
A **virtual environment** (`.venv`) is a private folder of libraries for one project.
Without it, every project on your Mac would share one set of libraries, and upgrading
a library for one project could break another.

- `python3 -m venv .venv` creates the folder.
- `source .venv/bin/activate` tells this terminal to use it. You have to do this **in every new terminal window**.
- `deactivate` switches it off again.

If you move the project folder, delete `.venv` and create it again. A venv remembers its own
full path, so a moved one stops working.

### What is requirements.txt?
A plain list of library names. `pip install -r requirements.txt` reads it (`-r` = "read from file")
and installs everything on it. To add a library later: run `pip install <name>`, then add the name to the file.

## Running the app

| What | Command | Then open |
|---|---|---|
| Dashboard | `streamlit run app.py` | http://localhost:8501 (opens by itself) |
| API | `uvicorn api:app --reload` | http://127.0.0.1:8000/docs |
| Tests | `pytest` | results print in the terminal |

- You can run the dashboard and the API at the same time, in two terminal windows.
- Stop either one with **Ctrl + C** in its terminal.
- `--reload` makes the API restart by itself whenever you save `api.py`. Streamlit does the same:
  save `app.py`, and the browser offers to **Rerun**.

## Putting it online (Streamlit Community Cloud)
1. Push the project to GitHub.
2. At https://share.streamlit.io choose **Create app**, then this repository, branch `main`, file `app.py`.
3. Under **Advanced settings**, pick the newest Python version offered (3.11 or newer), then **Deploy**.

Good to know: recorded spot prices (`data/`) start empty and can be lost when the app restarts, an unused app goes to sleep,
and only the dashboard is online. The API stays private to the computer that runs it.

## Common problems

| Problem | Fix |
|---|---|
| `command not found: streamlit` | You forgot `source .venv/bin/activate` |
| `ModuleNotFoundError: No module named 'src'` | Run the command from the project folder (`cd` there first) |
| "Couldn't load prices" | No internet, or Yahoo is down. If `data/` has an older copy, the app uses that instead |
| Port 8501 already in use | The dashboard is already running somewhere. Close the other one, or add `--server.port 8502` |
