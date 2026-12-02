# Live demo on your ServiceNow developer instance

This runs the proposal's three-minute path, **"policy diff to impact report"**, against
your own ServiceNow developer instance, with **fictional data only**: a made-up Directive
(the "Directive on Example Widgets") and ten made-up AI systems whose names start with
"DEMO –". The hub reads those systems from ServiceNow, works out which ones a change to
the Directive affects, ranks them by impact level, creates one GovHub task per affected
system in ServiceNow, and estimates the reviewer hours needed.

It only ever touches records marked DEMO. It refuses to run if anything else would be
touched, and it never deletes anything.

## Before the demo (once)

1. **The instance is connected.** Follow `docs/servicenow-pdi-setup.md` until
   `make servicenow-check` passes.
2. **The hub runs on your computer, in demo mode.** In the hub's folder: `make up` (needs
   Docker; the first time takes a few minutes). Leave it running. `make up` starts the hub
   in demo mode, which is the only mode where the fictional presenter "Pat Presenter" and
   the three DEMO groups exist: a real deployment (sign-in through your organization)
   refuses both.
3. **Make the fictional records.** Run:

   ```bash
   make demo-servicenow-seed
   ```

   It writes four import files to `integrations/servicenow/demo/` and lists what is in
   them: three DEMO groups, three DEMO departments, four fictional owners
   (`@example.invalid`), and ten DEMO AI systems with impact levels I to IV and different
   lifecycle states (In Production, Pilot, Implementing, Retired). Two are messy on
   purpose: **DEMO-SYS-009** has no impact level and **DEMO-SYS-010** has a lifecycle code
   (5) that business applications do not have. They show that missing
   or odd fields never block the hub: they become data gaps.

   Why files and not a script: the hub's own ServiceNow user may only read the inventory,
   and the hub never asks for an administrator's password. So an administrator loads the
   files by hand. Loading them again updates the same records; it never makes copies.

4. **Load the files, as admin, in this order.** For each file:
   1. In ServiceNow's menu search box, type the list name below and press Enter.
   2. Right-click any column heading of the list and choose **Import XML**.
   3. Choose the file, then **Upload**.

   | Order | List to open | File |
   |---|---|---|
   | 1 | `sys_user_group.list` | `1-groups.xml` |
   | 2 | `cmn_department.list` | `2-departments.xml` |
   | 3 | `sys_user.list` | `3-owners.xml` |
   | 4 | `cmdb_ci_business_app.list` | `4-ai-systems.xml` |

5. **Check.** Run `make demo-servicenow-seed` again. For each system it shows the
   lifecycle code the instance stores, its label and what the hub makes of it (for
   example `install_status 2 (Pilot) -> pilot`), and it ends with
   "All 10 DEMO systems are on the instance (two have data gaps on purpose)."

   It checks that the instance holds exactly what the files set: DEMO-SYS-008 is Retired
   (3), DEMO-SYS-005 is Pilot (2), DEMO-SYS-006 is Implementing (0), and only DEMO-SYS-009
   and DEMO-SYS-010 have data gaps. If anything differs (your instance labels the codes
   differently from the mapping, or the systems are still retired after a reset), it
   prints a `FAIL` line saying what, and the demo refuses to run until it is fixed: the
   results would not match this guide.

6. **Rehearse without writing anything:**

   ```bash
   make demo-servicenow DRY_RUN=1
   ```

   It reads the DEMO systems and prints everything the demo would do, without creating
   any task in ServiceNow.

## Running the demo

```bash
make demo-servicenow
```

It prints five short steps. What to show on screen for each (replace `<instance>` with
your instance address, e.g. `https://dev12345.service-now.com`):

| Step | What the command prints | What to open on screen |
|---|---|---|
| 1. Inventory | how many DEMO AI systems it read from ServiceNow, and which have data gaps | ServiceNow: `<instance>/cmdb_ci_business_app_list.do?sysparm_query=correlation_idSTARTSWITHDEMO-SYS-`, and point at DEMO-SYS-009 and DEMO-SYS-010 |
| 2. Policy change | the fictional Directive's change from 2023 to 2025: how many checks it affects, how many obligations changed ("should" became "must") | The hub: `http://127.0.0.1:8004`, **1. Policy change**, compare 2023-01-01 with 2025-01-01 |
| 3. Impact report | the affected DEMO systems, highest impact level first, and which were left out and why (the retired one). DEMO-SYS-009 comes first: a missing impact level is treated as the strictest until the owner fills it in | The hub: choose **Change person** > **Pat Presenter (fictional)** (the reviewer of the DEMO groups), then **2. Impact report** |
| 4. GovHub tasks | one task number per affected system, each checked by reading it back, with its address | ServiceNow: `<instance>/u_govhub_task_list.do?sysparm_query=correlation_idSTARTSWITHDEMO-`, then open one task: title, description, priority, due date, work note |
| 5. Reviewer effort | the reviewer hours the change needs per group, and which groups are over their weekly capacity | The hub: **2. Impact report**, effort section |

Every value is fictional, and the due dates and capacities are placeholders.

Before writing any task it also checks the impact report: DEMO-SYS-008 must be left out
as retired and every other DEMO system must be in it; otherwise it stops with nothing
written.

If a step fails, the command stops and says why in plain words (the same messages as
`make servicenow-check`, whose Troubleshooting section in `docs/servicenow-pdi-setup.md`
applies). It writes nothing more after a failure.

## After the demo: reset

```bash
make demo-servicenow-reset
```

This **closes** every open task whose ID starts with DEMO (it never deletes them) and
prints each one. Add `DRY_RUN=1` to see what it would close first.

To also retire the DEMO AI systems, an administrator imports
`integrations/servicenow/demo/reset-retire-ai-systems.xml` on `cmdb_ci_business_app.list`
(same steps as above). To bring them back, import `4-ai-systems.xml` again.

Running the demo again after a reset creates fresh tasks (their IDs end in `-R2`, `-R3`,
...); the closed ones stay closed. Running it twice without a reset reuses the open tasks
and creates nothing new.

## Safety rails

- It refuses to run unless the instance's host name is in `CONNECTOR_ALLOWED_HOSTS`
  (`.env.servicenow`).
- It reads only AI systems whose ID starts with `DEMO-SYS-`, and checks every one again;
  any other record stops the run before anything is written.
- Every task it creates, updates or closes must have an ID starting with `DEMO-`; this is
  checked before each write, and for all tasks before the first one is created.
- Every task it creates is read back; if ServiceNow quietly dropped a field, it stops.
- It never deletes anything, and `DRY_RUN=1` writes nothing at all.
