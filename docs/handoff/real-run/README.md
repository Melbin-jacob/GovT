# Run the hub with a real AI model (`make real-run`)

This guide is for whoever runs the hub's tests with a real, self-hosted AI model for the
first time. You do not need to know the code. The technical details behind each step are
in `docs/model-setup.md`.

## What it does

The hub never sends anything to an outside AI service: the model runs on a machine you
control. `make real-run` connects to that model, runs the hub's **synthetic** test cases
through it (fictional evidence only, never real data), checks the results against the
release gates, and writes a short report you can send back to the project.

It runs three sets of cases: the assessment cases, the rulebook-drafting cases, and the
cases on the five Canadian frameworks (each framework must be covered).

You can run it on an ordinary computer (slow, but enough to try it) or on a rented GPU
machine in a Canadian region (fast, and what the project wants measured).

## Option A: quick start on your own computer (CPU)

You need about 16 GB of memory (32 GB is better), 10 GB of free disk space, and an hour
the first time.

1. Install the hub's tools once: `make setup` (in the hub's folder).
2. Start a small model on your computer, following **"Quick start: CPU with llama.cpp"**
   in `docs/model-setup.md` (build llama.cpp, download Qwen3-8B, start the server). Leave
   that terminal open: the model server must keep running.
3. In a second terminal, in the hub's folder, run (one command):

   ```bash
   MODEL_GATEWAY_URL=http://127.0.0.1:8080 MODEL_GATEWAY_MODEL=qwen3-8b \
   MODEL_GATEWAY_ALLOWED_HOSTS=127.0.0.1 \
   REAL_RUN_HARDWARE="my laptop: 8 cores, 32 GB, no GPU" make real-run
   ```

   Describe your computer in `REAL_RUN_HARDWARE`: it goes into the report.

Expect several minutes per case on a CPU. That is normal.

## Option B: a rented 48 GB GPU in a Canadian region

This is the setup the project wants numbers from. It costs money while the machine is on:
turn it off as soon as the run is done.

1. **Rent the machine.** With your cloud provider, create a virtual machine with one GPU
   that has 48 GB of memory (an L40S or A6000 class card), in a **Canadian region**, with
   Ubuntu 22.04 or 24.04. Ask for the NVIDIA driver and Docker with GPU support, or install
   them. Do not open any port to the internet except SSH.
2. **Start the model on it.** Follow **"GPU VM in a Canadian region with vLLM"** in
   `docs/model-setup.md` (download Mistral Small 3.2 24B, start vLLM). The model server
   listens only inside the machine.
3. **Connect from your computer** through SSH (this keeps the model private):

   ```bash
   ssh -N -L 8000:127.0.0.1:8000 <user>@<machine address>
   ```

   Leave it running.
4. **Run the tests** from your computer, in the hub's folder (one command):

   ```bash
   MODEL_GATEWAY_URL=http://127.0.0.1:8000 MODEL_GATEWAY_MODEL=mistral-small-3.2-24b \
   MODEL_GATEWAY_ALLOWED_HOSTS=127.0.0.1 \
   REAL_RUN_HARDWARE="1x L40S 48 GB, vLLM FP8, <provider> Canada region" make real-run
   ```

5. **Turn the machine off** (delete it if you will not use it again).

## What you get

`make real-run` first checks that the model answers. Then it runs the cases and writes
**`real-run-output/report.md`** (not added to git). The report holds numbers, codes and
case IDs only:

- the model, the hardware you described, and how long each assessment took;
- accuracy and calibration, in English and in French separately;
- the result of each release gate (assessment, drafting, five Canadian frameworks):
  PASSED or FAILED;
- the case IDs and verdicts.

It never contains evidence text, case wording, prompts or the model's replies: the script
checks the report for any sentence from the test material and refuses to finish if it
finds one.

The command ends with one of: report written (even if a gate failed, the report says
which), a leak was found (the report is not written), or the model server could not be
used (check that it is running and that the address and `MODEL_GATEWAY_ALLOWED_HOSTS`
match).

## What the numbers mean (and don't mean)

These are **synthetic** cases written for testing, not labels from human experts. The
report shows how the model behaves on them and whether the hub's safeguards hold with a
real model. It is **not** a measure of accuracy on real policy evidence: that needs
human-labelled cases (see `docs/accuracy-cases.md`). Send the report back to the project;
it fills in the "pending real data" items of the claims table.
