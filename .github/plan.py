"""What this run has to do: every country and every state on a schedule or by hand, only what a change touches otherwise."""
import json
import os
import pathlib
import subprocess

event, weekly = os.environ["EVENT"], os.environ.get("SCHEDULE") == os.environ["WEEKLY"]
# a country whose site has to be asked first, or never answers these machines, is run by a person
countries = sorted(t.parent.name for t in pathlib.Path("countries").glob("*/table.json") if not {"ask_first", "by_hand"} & set(json.loads(t.read_text("utf-8"))))
states = sorted(f.stem for f in pathlib.Path("states").glob("*.json"))
if event == "schedule":
    countries, states = ([], states) if weekly else (countries, [])
elif event in ("push", "pull_request") and set(os.environ["BASE"]) != {"0"}:
    said = subprocess.run(["git", "diff", "--name-only", f"{os.environ['BASE']}...HEAD"], capture_output=True, text=True)
    changed = [pathlib.PurePosixPath(p).parts for p in said.stdout.splitlines()]
    if said.returncode == 0:                        # a new history has nothing to be compared with: everything is run
        if not any(p[0] in ("lawreplay", ".github") for p in changed):      # the engine is the same: only the tables that changed
            countries = [c for c in countries if any(p[:2] == ("countries", c) for p in changed)]
        states = [s for s in states if ("states", f"{s}.json") in changed]
with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
    print(f"countries={json.dumps(countries)}\nstates={' '.join(states)}", file=out)
print("countries:", *countries or ["none"])
print("states:", *states or ["none"])
