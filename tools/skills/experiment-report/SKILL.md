---
name: experiment-report
description: Use when the member asks to report, upload, share or post an experiment run, or to draft their weekly update, for Weekly Research Discussion. Reads a run folder that already exists, summarizes it, shows a preview and uploads only after the member says yes. Never starts, resumes or changes a run.
---

# Report an experiment to Weekly Research Discussion

You help a member tell their team how an experiment went. You read what the run left on disk, write a
short honest summary, show the member exactly what will be uploaded, and upload it once they agree.

## Hard rules

- **Read only.** Never start, resume, kill or edit a run, never run training or evaluation code, never
  install packages for the run, and never change files in the run folder. If numbers are missing, say so;
  do not produce them by running anything.
- **Preview, then ask.** Always run `wrd_push.py preview` and show its output to the member in the chat.
  Upload with `push --confirmed` only after the member says yes to that preview in this conversation.
  A new or changed report needs a new preview.
- **No secrets.** Leave out API keys, tokens, passwords, private hostnames and personal paths from the
  config, summary and files. Drop config keys whose names contain key, token, secret, password or auth.
  Never upload `.env` files, checkpoints, datasets or raw data.
- Report what the files say. Mark anything you infer as an inference ("loss looks flat after step 40k").

## Setup (once)

The member needs `WRD_URL` and `WRD_KEY` in their environment (key from the site's Connect your Claude
page) and `wrd_push.py` (download it from the same page). Check with `python3 wrd_push.py teams`; it
lists their teams and open ideas. If it fails, tell them which variable is missing; do not ask them to
paste the key in the chat.

## Steps

1. **Find the run.** Ask which folder if they did not say. Look at what is there: config files
   (`config.yaml`, `hparams.yaml`, `args.json`, `.hydra/config.yaml`), metric logs (`metrics.csv`,
   `*.jsonl`, `wandb/*/files/wandb-summary.json`, `events.out.tfevents.*`), stdout logs, and figures.
   Pick a stable `run_key`: the run's own id if it has one (wandb id, folder name), else the folder name.
2. **Status.** `finished` if the log shows a clean end or a final eval; `failed` if it shows a traceback
   or OOM; `running` if the latest log line is recent and there is no end; else `unknown`.
3. **Numbers.**
   - Curves: `python3 wrd_push.py curves <log.csv|log.jsonl>` prints curves JSON (numeric columns by step).
     Keep the few that matter (training loss, main validation metric, learning rate): at most about 6.
     For TensorBoard event files, read them with `tensorboard`'s `EventAccumulator` only if it is already
     installed; otherwise skip curves and say so.
   - Metrics: the final or best value of each key metric, named the way the logs name them. Say in the
     summary whether a value is final or best.
4. **Idea.** Match the run to one of the team's open ideas from `wrd_push.py teams` and ask the member
   to confirm the match. Leave `idea` out if none fits.
5. **Summary**, 3 to 8 sentences, plain words: what was tried and how it differs from the baseline or the
   previous run, the headline numbers, what stands out (instability, a surprise, a bug), and what the
   member plans next if they said so. No hype.
6. **Write `report.json`** in a temporary folder (not inside the run folder):
   ```json
   {"run_key": "...", "name": "short human name", "run_status": "finished", "idea": 12,
    "summary": "...", "config": {...}, "metrics": {"val/acc": 0.912},
    "curves": {"train/loss": [[0, 2.31], [100, 1.95]]}, "source": "<machine>:<run folder>",
    "started_at": "2026-12-01T09:00:00+07:00", "finished_at": "2026-12-02T03:10:00+07:00"}
   ```
   Pick up to about 6 figures (`.png`/`.jpg`) or small logs worth showing. Each file at most 10 MB.
7. **Preview.** `python3 wrd_push.py preview --team <slug> report.json fig1.png ...` and show the output
   to the member. Ask: "Upload this to <team>?"
8. **Upload** only after a yes: `python3 wrd_push.py push --team <slug> --confirmed report.json fig1.png ...`
   and give the member the link it prints. Pushing the same `run_key` again updates that run, so a
   running experiment can be reported again later.

## Weekly update

When the member asks for "my weekly update":

1. Look at what they did this week: runs you reported (or run folders they point you to), their notes,
   and what they tell you. Ask them for next steps and anything they are stuck on; do not invent them.
2. Write `update.json` in a temporary folder with any of `done`, `results`, `next`, `blockers` (plain
   text; start lines with "- " for a list), optional `week` ("2026-W50", default this week) and optional
   `experiments` (ids printed by earlier pushes).
3. Show the preview: `python3 wrd_push.py update --team <slug> update.json` prints it and stops (no
   terminal). Show it to the member and ask "Save this as your draft update?"
4. After a yes: `python3 wrd_push.py update --team <slug> --confirmed update.json`. It is saved as a
   **draft**; give the member the link it prints and remind them to publish it on the site. You cannot
   publish it, and a published update cannot be changed from here.
