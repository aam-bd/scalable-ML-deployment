# Deployment kit: how to run it

## Files

| File | Purpose |
|---|---|
| `00_DEPLOYMENT_SPEC.md` | Shared spec and hard rules. Fill in the Environment section first. |
| `PHASE_D1` to `PHASE_D8` | One full prompt per phase. Paste the **whole file** into Antigravity (plan mode). |
| `PROGRESS.md` | Log the agent updates. Lets a new session resume. |
| `requirements.txt`, `.gitignore` | Laptop tooling and secret/large-file protection. |

## Before you start

1. Finish and back up the training project (Phase 4 artifacts verified).
2. Create the new project folder, copy these files in, and fill in the spec's Environment section.
3. Check you have: Docker, `kubectl`, `kind` on the laptop, and SSH access ready for the new VMs.
4. Be ready to create the five new VMs yourself in Proxmox in D3 (the agent writes the runbook). **Do not give the agent Proxmox host credentials.** Give it SSH access only to the new VMs.

## Phase order and what you do yourself

| Phase | Your manual part |
|---|---|
| D1 | Review the equivalence numbers |
| D2 | Approve any package installs |
| D3 | Create the VMs from the runbook, tick the checklist, give VM-only SSH access |
| D4 | Keep other VMs idle, screenshot the Proxmox CPU graph during runs, approve the SLO |
| D5 | Approve the spike size |
| D6 | Keep the cluster otherwise idle |
| D7 | Test the public URL from a phone on mobile data |
| D8 | Read the claims check yourself |

## Running a phase

1. Paste the phase file into Antigravity in plan mode.
2. Read the plan before approving. It must stay inside the phase.
3. Check the **Gate** yourself in the output files and `PROGRESS.md`, not only in the agent's summary.
4. Continue only when the gate passes.

## Tips

- If a session gets long, start a new one: "Read PROGRESS.md and continue with the next step of the current phase."
- Back up `results/raw/` after each benchmark phase. Raw data is the only thing that cannot be regenerated cheaply.
- Never let the agent rerun experiments to get nicer numbers. Bad runs are flagged, not deleted.
- For class: benchmarks come from the LAN, the live public demo comes from the tunnel, and the HPA demo needs access to the cluster. If the classroom is on a different network, plan the fallback in D7.
