# Evaluator walkthrough (5 minutes) / Visite guidée pour les évaluateurs (5 minutes)

Start the demo with `make demo-all` (Docker only; it prints the address and the fictional
people), then open http://127.0.0.1:8004. Everything you see is **synthetic**: a fictional
"Directive on Example Widgets" stands in for the redacted Directive update (official policy
text is never shipped with the hub), and every system, department and person is fictional.

The steps follow the demo order of the proposal. Where something the proposal describes is
not built yet, the step says so. `docs/claims.md` lists every claim with its evidence and
status.

Labels in **[brackets]** are exactly what the screen shows (a test checks each one).

## English

Choose **[English]** on the first page. You are acting as the fictional reviewer
`demo-reviewer-01`; the **[Change person]** button in the header switches to any other
fictional person.

| # | Click | You see | What it proves |
|---|---|---|---|
| 1 | **[1. Policy change]**; choose **[Older version]** 2023-01-01 and **[Newer version]** 2025-01-01; **[Compare]** | The two versions of the synthetic directive side by side, clause by clause: modified, added, split and renumbered clauses. | A rule change is loaded as versioned text and compared clause by clause, with typography and renumbering told apart from real changes. |
| 2 | Same page | Every change in obligation words flagged (for example "should" becoming "must"). | "Must" never quietly becomes "should": plain code, not AI, detects obligation words. |
| 3 | **[See the impact of this change]** | **[Affected systems ranked by impact level]**: each system with its impact level, the changed checks that apply to it and why. | The impact map finds every affected system and ranks it; a system with an unknown impact level is ranked as level IV. |
| 4 | Same page | **[One task per system, created in ServiceNow]**: task numbers from the (mock) ServiceNow instance, owner, evidence needed, due date (PLACEHOLDER dates). | Remediation goes to ServiceNow as tasks (never incidents), one per owner. |
| 5 | Same page | **[Effort per responsible group against weekly capacity]**: reviewer hours needed per department; a department over its capacity is flagged. | The reviewer-hours forecast works. A group over its capacity gets a plan: the review queue shows **[Staged rollout proposed]** (highest impact first, later waves with extended due dates, PLACEHOLDER values), and only the group's governance lead can **[Confirm this plan]**. |
| 6 | **[5. System inventory]** | Systems with missing fields first, each gap labelled (for example "Missing: owner"). | An incomplete ServiceNow record never blocks: missing fields become data gaps, a data-gap task in ServiceNow, and "unable to determine" for checks that need the missing fact. The demo uses one inventory holding both complete and incomplete records, rather than two runs. |
| 7 | **[Go to the review queue]** (from the impact page) or **[3. Review queue]**; open a finding; **[Start review]**; choose **[Accept with remediation]**, fill in **[Reason or note]** and the remediation; **[Record decision]** | The finding's verdict, confidence, cited clause and evidence; after the decision, the plan-of-action (POA&M) version it created. | Only a person decides; every decision is timed by the server and recorded. |
| 8 | **[See the decision log]**; **[Verify the log]** | "The log is intact", with the external checkpoints (file and ServiceNow work notes) matching. | The decision log is hash-chained per department and checked against copies kept outside the database. |

Beyond the five minutes (optional): **[6. Rulebook drafts]** (AI-drafted control changes,
approved by a governance officer who did not edit them, both languages opened first);
**[7. Data settings]**, **[8. Break-glass access]** and **[9. Access log]** (switch to
`demo-tenant-admin-01` or `demo-platform-admin-01` with **[Change person]**);
**[Monitoring]** (a measured breach becomes a finding in the review queue; mappings to
DADM checks are proposed, unverified); **[Other frameworks]** (an illustrative, unverified
NIST AI RMF subset linked to DADM checks by a crosswalk). On the review queue:
**[Accept the selected findings]** (batch accept, one log record each) and
**[Blind re-check]**.

## Français

Choisissez **[Français]** sur la première page. Vous agissez comme la personne fictive
`demo-reviewer-01`, réviseure; le bouton **[Changer de personne]** de l'en-tête permet de
passer à une autre personne fictive.

| # | Cliquez | Vous voyez | Ce que cela démontre |
|---|---|---|---|
| 1 | **[1. Changement de politique]**; choisissez **[Version antérieure]** 2023-01-01 et **[Version plus récente]** 2025-01-01; **[Comparer]** | Les deux versions de la directive synthétique côte à côte, disposition par disposition : dispositions modifiées, ajoutées, scindées et renumérotées. | Un changement de règle est chargé comme texte versionné et comparé disposition par disposition; la typographie et la renumérotation sont distinguées des vrais changements. |
| 2 | Même page | Chaque changement des mots d'obligation signalé (par exemple « devrait » qui devient « doit »). | Un « doit » ne devient jamais discrètement un « devrait » : du code simple, pas l'IA, détecte les mots d'obligation. |
| 3 | **[Voir l'incidence de ce changement]** | **[Systèmes touchés classés par niveau d'incidence]** : chaque système, son niveau d'incidence, les contrôles modifiés qui s'y appliquent et pourquoi. | La carte d'incidence trouve chaque système touché et le classe; un système au niveau d'incidence inconnu est classé au niveau IV. |
| 4 | Même page | **[Une tâche par système, créée dans ServiceNow]** : numéros de tâche de l'instance ServiceNow (simulée), responsable, preuves demandées, échéance (dates PROVISOIRES). | Les mesures correctives vont dans ServiceNow comme tâches (jamais comme incidents), une par responsable. |
| 5 | Même page | **[Effort par groupe responsable par rapport à la capacité hebdomadaire]** : heures d'examen nécessaires par ministère; un ministère au-delà de sa capacité est signalé. | La prévision des heures d'examen fonctionne. Un groupe au-delà de sa capacité reçoit un plan : la file d'examen affiche **[Déploiement échelonné proposé]** (incidence la plus élevée d'abord, les vagues suivantes avec des échéances prolongées, valeurs PROVISOIRES), et seul le responsable de la gouvernance du groupe peut **[Confirmer ce plan]**. |
| 6 | **[5. Inventaire des systèmes]** | Les systèmes aux champs manquants d'abord, chaque lacune indiquée (par exemple « Manquant : responsable »). | Un dossier ServiceNow incomplet ne bloque jamais : les champs manquants deviennent des lacunes de données, une tâche de lacune dans ServiceNow et « impossible à déterminer » pour les contrôles qui en dépendent. La démo utilise un seul inventaire avec des dossiers complets et incomplets, plutôt que deux passages. |
| 7 | **[Aller à la file d'examen]** (depuis la page d'incidence) ou **[3. File d'examen]**; ouvrez une constatation; **[Commencer l'examen]**; choisissez **[Accepter avec mesures correctives]**, remplissez **[Motif ou note]** et la mesure corrective; **[Consigner la décision]** | Le verdict, la confiance, la disposition citée et les preuves; après la décision, la version du plan d'action (POA&M) créée. | Seule une personne décide; chaque décision est chronométrée par le serveur et consignée. |
| 8 | **[Voir le registre des décisions]**; **[Vérifier le registre]** | « Le registre est intact », les points de contrôle externes (fichier et notes de travail ServiceNow) concordant. | Le registre des décisions est chaîné par hachage pour chaque ministère et vérifié contre des copies conservées hors de la base de données. |

Au-delà des cinq minutes (facultatif) : **[6. Ébauches du recueil de règles]**,
**[7. Paramètres des données]**, **[8. Accès d'urgence]** et **[9. Journal des accès]**
(passez à `demo-tenant-admin-01` ou `demo-platform-admin-01` avec **[Changer de personne]**);
**[Surveillance]** (un dépassement mesuré devient une constatation dans la file d'examen;
les correspondances avec les contrôles de la DADM sont proposées, non vérifiées);
**[Autres cadres]** (un sous-ensemble illustratif et non vérifié du NIST AI RMF, rattaché
aux contrôles de la DADM par une table de correspondance). Dans la file d'examen :
**[Accepter les constatations sélectionnées]** (acceptation groupée, un enregistrement par
constatation) et **[Nouvel examen à l'aveugle]**.

*French text written by Claude Code, unverified (like the UI strings, docs/fr-ui-strings.md).*
