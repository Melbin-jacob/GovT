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
a role, the `GovHub Task` table with its fields and its access settings, the access rules
for that table and for each field the hub writes, and two fields on the AI-system records.

1. Sign in to your instance as `admin`.
2. **Elevate to security_admin**: open your user menu (top right), choose **Elevate role**,
   tick **security_admin**, then **Update**. The update set contains access rules, and
   ServiceNow only commits those with this elevated role.
3. In the menu (**All**), open **System Update Sets > Retrieved Update Sets**.
4. Choose **Import Update Set from XML**, select `govhub-update-set.xml`, then **Upload**.
5. Open the update set named **GovHub integration v2**.
6. Choose **Preview Update Set**. When the preview finishes, choose **Commit Update Set**.
7. Open `https://<your instance>/cache.do` once (as admin) to clear the instance's cache,
   so the new access rules apply straight away.

**One known error message.** The commit log may show one error
"FAILED TRYING TO EXECUTE ON CONNECTION", yet the two AI-system fields are still created (this happened on a real
instance). Check: **All > System Definition > Dictionary**, filter *Table* =
`cmdb_ci_business_app` and *Column name* starts with `u_`: you should see
`u_aia_impact_level` and `u_govhub_profiles`. If both are there, carry on.

**Status of this file.** Version 1 was tried on a real developer instance and needed three
hand fixes, now built into version 2: every record in the global scope, the table's
application access, and access rules for each field the hub writes. Version 2 has not yet
been imported into a fresh instance. If its preview reports problems, do not force the
commit: create the same things by hand with steps 1 to 4 of `docs/servicenow-setup.md`, and
tell the project what the preview said.

**If `GovHub Task` already exists** (for example from an earlier manual setup or from
version 1), the import overlaps with it and can leave duplicate access rules, and an
inactive *delete* rule. Check and clean up after the commit:

1. Open **All > System Security > Access Control (ACL)** (still elevated to security_admin)
   and filter *Name* starts with `u_govhub_task`.
2. Each name and operation should appear **once**, active, with only the role
   `u_govhub_task_writer`. The ones from the update set say "(u_govhub_task_writer only)" in
   their description.
3. Deactivate any duplicate that is not from the update set, and any rule for the
   **delete** operation (the hub never deletes). Never add `itil` or `task_editor`.
4. Open `https://<your instance>/cache.do` again.

The Troubleshooting section below has a script that lists these rules for you.

## 3. Create the integration user

The hub signs in as its own user that can only use the web-service interface, never the
normal ServiceNow screens.

1. Open **All > User Administration > Users** and choose **New**.
2. Fill in:
   - **User ID**: `govhub.integration`
   - **First name** `GovHub`, **Last name** `Integration`
   - **Web service access only**: ticked. On newer releases this box is not on the form;
     instead tick **Internal Integration User** and set **Identity type** to **Machine**.
   - **Time zone**: `UTC`
3. Choose **Submit**, open the user again, and choose **Set Password**. On newer releases
   it only offers **Generate**: that is fine. Copy the generated password somewhere safe
   for step 5; you will not see it again. Symbols in it are fine.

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
(the address without `https://`). Each line in the file says what it is.

Paste the password exactly as generated, straight after `SERVICENOW_PASSWORD=`, on one
line: everything after the first `=` is the password, symbols included. Do **not** wrap it
in `< >`. Quotes around the whole value are removed, so if a generated password starts or
ends with a quote character, generate another one. This file stays on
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
| 4 Create a test task | the user can create a task in `GovHub Task`, and its title, description, priority and state were really stored |
| 5 Add a work note | the user can add a work note, and the note was really stored |
| 6 Clean up the test task | the test task is closed and its state was really stored (the hub never deletes tasks) |

After each of steps 4 to 6 the check reads the task back. This matters: when an access
rule denies a field, ServiceNow answers "success" but quietly does not keep that field.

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
| `not stored` | The instance accepted the change but did not keep the fields named. This is almost always field access rules inherited from Task, which ask for `itil`. | Make sure the update set's field rules (`u_govhub_task.*`, `u_govhub_task.short_description`, `u_govhub_task.description`, `u_govhub_task.state`, `u_govhub_task.priority`, `u_govhub_task.work_notes`) are committed and active, open `cache.do`, run again. Do not give the user `itil`. See Troubleshooting. |
| `error 403` with "Failed API level ACL Validation" | The table or its fields have no application scope. | Run the table-settings script below; if a scope is empty, set it to Global (or re-import version 2), then open `cache.do`. |
| `not in CONNECTOR_ALLOWED_HOSTS` | The hub only calls hosts you list. | Put the instance's host name (without `https://`) in `CONNECTOR_ALLOWED_HOSTS`. |
| `must use https` | The address starts with `http://`. | Use the `https://` address. |

## Troubleshooting

These scripts only **read** and print; they change nothing. Run them as admin in
**All > System Definition > Scripts - Background** (paste, then **Run script**). Results
appear at the bottom of the page.

**1. Table settings and scope** (expect scope Global, access public, read/create/update
true, delete false, web services true):

```javascript
var t = new GlideRecord('sys_db_object');
if (t.get('name', 'u_govhub_task')) {
  gs.info('table scope=' + t.sys_scope.getDisplayValue() + ' access=' + t.access +
    ' read=' + t.read_access + ' create=' + t.create_access + ' update=' + t.update_access +
    ' delete=' + t.delete_access + ' web services=' + t.ws_access +
    ' extends=' + t.super_class.getDisplayValue());
}
var d = new GlideRecord('sys_dictionary');
d.addQuery('name', 'u_govhub_task');
d.query();
while (d.next()) gs.info('field ' + (d.element || '(table)') + ' scope=' + d.sys_scope.getDisplayValue());
```

**2. Access rules per field**, for the GovHub table and the Task rules it inherits (each
GovHub rule should be active, once, with only `u_govhub_task_writer`):

```javascript
var names = ['u_govhub_task', 'task'];
for (var i = 0; i < names.length; i++) {
  var a = new GlideRecord('sys_security_acl');
  a.addQuery('name', 'STARTSWITH', names[i]);
  a.orderBy('name');
  a.query();
  while (a.next()) {
    if (names[i] == 'task' && !/^task(\.(\*|short_description|description|state|priority|work_notes))?$/.test(a.name)) continue;
    var roles = [];
    var r = new GlideRecord('sys_security_acl_role');
    r.addQuery('sys_security_acl', a.sys_id);
    r.query();
    while (r.next()) roles.push(r.sys_user_role.getDisplayValue());
    gs.info(a.name + ' ' + a.operation.getDisplayValue() + ' active=' + a.active +
      ' roles=' + roles.join(','));
  }
}
```

**3. REST API access rules** (if your instance limits the Table API, the integration user
needs a role these allow):

```javascript
var a = new GlideRecord('sys_security_acl');
a.addQuery('name', 'CONTAINS', 'Table API');
a.query();
while (a.next()) gs.info(a.name + ' ' + a.operation.getDisplayValue() + ' active=' + a.active);
```

**4. The integration user's roles and settings** (expect `u_govhub_task_writer` and
`cmdb_read`, and no `itil` or `admin`):

```javascript
var u = new GlideRecord('sys_user');
if (u.get('user_name', 'govhub.integration')) {
  gs.info('active=' + u.active + ' web service only=' + u.getValue('web_service_access_only') +
    ' internal integration=' + u.getValue('internal_integration_user') +
    ' identity type=' + u.getValue('identity_type'));
}
var h = new GlideRecord('sys_user_has_role');
h.addQuery('user.user_name', 'govhub.integration');
h.query();
while (h.next()) gs.info('role ' + h.role.getDisplayValue() + ' inherited=' + h.inherited);
```

**5. The test task, read back** (what ServiceNow really stored):

```javascript
var g = new GlideRecord('u_govhub_task');
g.addQuery('correlation_id', 'GOVHUB-SMOKE-TEST');
g.query();
while (g.next()) {
  gs.info(g.number + ' state=' + g.state.getDisplayValue() + ' priority=' + g.priority +
    ' title=' + g.short_description);
  gs.info('description=' + g.description);
  gs.info('last work note=' + g.work_notes.getJournalEntry(1));
}
```

**6. The lifecycle choice list** (`install_status`), and what the DEMO systems store.
The hub reads the stored code. Business applications have their own list, which
overrides the generic CMDB one: expect `cmdb_ci_business_app install_status` 0 Implementing,
1 In Production, 2 Pilot, 3 Retired, 4 Under Evaluation (the generic `cmdb_ci` list is
1 Installed, 2 On Order, 3 In Maintenance, ..., 7 Retired). If your instance's list
differs, tell the project; the codes the hub uses are in
`[inventory.lifecycle_profiles.cmdb_ci_business_app]` in
`data/config/servicenow-mapping.toml`:

```javascript
var c = new GlideRecord('sys_choice');
c.addQuery('element', 'install_status');
c.addQuery('name', 'IN', 'cmdb_ci_business_app,cmdb_ci,cmdb');
c.addQuery('language', 'en');
c.orderBy('name');
c.orderBy('sequence');
c.query();
while (c.next()) gs.info(c.name + ' install_status ' + c.value + ' = ' + c.label +
  ' inactive=' + c.inactive);
var a = new GlideRecord('cmdb_ci_business_app');
a.addQuery('correlation_id', 'STARTSWITH', 'DEMO-SYS-');
a.orderBy('correlation_id');
a.query();
while (a.next()) gs.info(a.correlation_id + ' install_status stored=' +
  a.getValue('install_status') + ' shown=' + a.getDisplayValue('install_status') +
  ' impact stored=' + a.getValue('u_aia_impact_level'));
```

**After any fix** to scope or access rules, open `https://<your instance>/cache.do` as
admin, then run `make servicenow-check` again.

## Next steps (optional)

- To try the demo with fictional groups, owners and AI systems, follow steps 6 and 7 of
  `docs/servicenow-setup.md`, then run `uv run connector-hub sync-inventory --dry-run`.
- To undo everything: open the update set and choose **Back Out**, then delete the
  `govhub.integration` user.
