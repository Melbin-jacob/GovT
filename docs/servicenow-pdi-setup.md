# Connect the hub to a ServiceNow developer instance (no coding needed)

This guide gets the hub talking to a free ServiceNow **Personal Developer Instance** (PDI).
It takes about 30 minutes, most of it waiting for the instance. You need a web browser and
a terminal on the machine where the hub's code is. Everything you create is for testing;
the demo records are fictional.

What the hub will be allowed to do on the instance: read the list of AI systems, and create,
update and close its own tasks in one table (`GovHub Task`). It never gets administrator
rights and never deletes anything.

## 1. Get a developer instance

1. Go to **developer.servicenow.com** and sign up (free), then sign in.
2. Choose **Request Instance**, pick the latest release, and wait until it says the instance
   is ready.
3. Write down the **instance address** (it looks like `https://dev12345.service-now.com`)
   and the **admin password** shown to you.

A developer instance goes to sleep ("hibernates") after a few hours without use. To wake it,
sign in at developer.servicenow.com and open the instance; give it a few minutes.

## 2. Import the GovHub update set

The file `integrations/servicenow/govhub-update-set.xml` creates everything the hub needs:
a role, the `GovHub Task` table with its fields, the access rules for that table, and two
fields on the AI-system records.

1. Sign in to your instance as `admin`.
2. In the menu (**All**), open **System Update Sets > Retrieved Update Sets**.
3. Choose **Import Update Set from XML**, select `govhub-update-set.xml`, then **Upload**.
4. Open the update set named **GovHub integration v1**.
5. Choose **Preview Update Set**. When the preview finishes, choose **Commit Update Set**.

**If the preview reports problems:** this file was built from ServiceNow's update-set
format but has not yet been tried on a real instance. Do not force the commit. Instead,
create the same things by hand with steps 1 to 4 of `docs/servicenow-setup.md` (role, table,
access controls, inventory fields; about 15 minutes), then carry on with step 3 below. Please
tell the project what the preview said, so the file can be fixed.

## 3. Create the integration user

The hub signs in as its own user that can only use the web-service interface, never the
normal ServiceNow screens.

1. Open **All > User Administration > Users** and choose **New**.
2. Fill in:
   - **User ID**: `govhub.integration`
   - **First name** `GovHub`, **Last name** `Integration`
   - **Web service access only**: ticked
   - **Time zone**: `UTC`
3. Choose **Submit**, open the user again, and choose **Set Password**. Copy the password
   somewhere safe for step 5; you will not see it again.

## 4. Give the user its role

1. On the user's page, find the **Roles** list at the bottom and choose **Edit**.
2. Add **`u_govhub_task_writer`** (created by the update set) and **`cmdb_read`**.
3. Choose **Save**. Do **not** add `admin`.

## 5. Tell the hub how to reach the instance

In a terminal, in the hub's folder:

```bash
cp .env.servicenow.example .env.servicenow
```

Open `.env.servicenow` in a text editor and fill in the four values: the instance address,
the user ID (`govhub.integration`), the password from step 3, and the instance's host name
(the address without `https://`). Each line in the file says what it is. This file stays on
your machine: it is ignored by git and must never be shared.

## 6. Run the check

```bash
make servicenow-check
```

It tries six things in order and prints one line for each:

| Step | What it checks |
|---|---|
| 1 Reach the instance | the address answers (the instance is awake and reachable) |
| 2 Sign in | the user ID and password are accepted |
| 3 Read the AI-system inventory | the user can read the AI-system records |
| 4 Create a test task | the user can create a task in `GovHub Task` |
| 5 Add a work note | the user can update that task |
| 6 Clean up the test task | the test task is closed (the hub never deletes tasks) |

If everything works, the last line is `All checks passed: the hub can work with this
instance.` Running the check again reuses the same test task. If a step fails, the line
starting with `FAIL` says what it usually means; the table below says the same.

## Common errors

| What you see | What it means | What to do |
|---|---|---|
| `error 401` | The user ID or password was refused. | Check `SERVICENOW_USERNAME` and `SERVICENOW_PASSWORD` in `.env.servicenow`; make sure the user is active; set the password again if unsure. |
| `error 403` | Signed in, but the user is not allowed to do that step. | Give the user `u_govhub_task_writer` and `cmdb_read` (step 4); check the update set was committed (step 2). |
| `error 404` | The table or record does not exist. | Commit the update set (step 2), or do the manual steps; check the table names in `data/config/servicenow-mapping.toml`. |
| `timeout` | The instance did not answer. | Check the address in `.env.servicenow`, your internet connection, and that the host name is in `CONNECTOR_ALLOWED_HOSTS`. |
| `hibernating` | The developer instance is asleep. | Sign in at developer.servicenow.com, wake the instance, wait a few minutes, run the check again. |
| `not in CONNECTOR_ALLOWED_HOSTS` | The hub only calls hosts you list. | Put the instance's host name (without `https://`) in `CONNECTOR_ALLOWED_HOSTS`. |
| `must use https` | The address starts with `http://`. | Use the `https://` address. |

## Next steps (optional)

- To try the demo with fictional groups, owners and AI systems, follow steps 6 and 7 of
  `docs/servicenow-setup.md`, then run `uv run connector-hub sync-inventory --dry-run`.
- To undo everything: open the update set and choose **Back Out**, then delete the
  `govhub.integration` user.
