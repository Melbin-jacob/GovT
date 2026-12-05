# Terminology check (data/terminology/terminology-en-fr.csv)

40 terms: 16 checked as Official or translator-decided, 24 Likely/Verify (warnings only).

## FAIL (0)

None.

## WARN (12 terms)

### T-019 'peer review' -> 'examen par les pairs'
- Likely: variants in use: 'examen par les pairs', 'examen complet'
  'examen par les pairs' in 3 place(s):
    - rules aia.rules.toml fact peer_review_published_date
    - rules dadm-section6.rules.toml fact peer_review_published_date
    - rules dadm-section6.rules.toml DADM-6.3.6-B
  'examen complet' in 3 place(s):
    - catalog dadm-section6 DADM-6.3.6-B statement
    - catalog aia AIA-C-PEER-II statement
    - catalog aia AIA-C-PEER-IV statement
  English mentions the term but the French uses none of ['examen par les pairs'] in 1 place(s):
    - catalog dadm-section6 DADM-6.3.6-B statement: "L'examen complet ou un résumé en langage clair est publié avant la mise en production."

### T-021 'human intervention' -> 'intervention humaine'
- Likely: variants in use: 'intervention humaine', 'participation humaine'
  'intervention humaine' in 1 place(s):
    - catalog aia AIA-C-HUMAN-III statement
  'participation humaine' in 1 place(s):
    - catalog dadm-section6 DADM-HUMAN statement

### T-022 'training data' -> "données d'entraînement"
- Verify: variants in use: "données d'entraînement", "données d'apprentissage"
  "données d'entraînement" in 2 place(s):
    - catalog gc-ai-principles GP-04 statement
    - catalog gc-ai-principles GP-06 statement
  "données d'apprentissage" in 1 place(s):
    - catalog dadm-section6 DADM-6.3.4-A statement
  English mentions the term but the French uses none of ["données d'entraînement"] in 1 place(s):
    - catalog dadm-section6 DADM-6.3.4-A statement: "Les données d'apprentissage sont validées comme étant pertinentes, exactes, à jour et conformes à la Politique sur les s"

### T-023 'input data' -> "données d'entrée"
- Likely: variants in use: "données d'entrée"
  "données d'entrée" in 2 place(s):
    - catalog dadm-section6 DADM-6.3.4-B statement
    - catalog aia AIA-C-EXPL-ALL statement
  English mentions the term but the French uses none of ["données d'entrée"] in 1 place(s):
    - catalog gc-ai-principles GP-04 statement: "Les données d'entraînement et d'entrée du système sont recueillies, utilisées et communiquées légalement, dans le respec"

### T-026 'IT and business continuity' -> 'continuité de la TI et des activités'
- Likely: variants in use: 'continuité de la TI et des activités'
  'continuité de la TI et des activités' in 1 place(s):
    - catalog dadm-section6 DADM-IT-CONTINUITY statement
  English mentions the term but the French uses none of ['continuité de la TI et des activités'] in 2 place(s):
    - rules dadm-section6.rules.toml fact continuity_plan_covers_system: 'Un plan de continuité des TI et des activités couvre le système'
    - rules dadm-section6.rules.toml DADM-IT-CONTINUITY: "Respecté lorsqu'un plan de continuité des TI et des activités couvre le système."

### T-030 'check' -> 'contrôle'
- Verify: variants in use: 'contrôle'
  'contrôle' in 96 place(s):
    - catalog dadm-section6 metadata title
    - catalog dadm-section6 metadata remarks
    - catalog psd metadata title
    - catalog psd metadata remarks
    - catalog aia metadata title
    - catalog aia metadata remarks
    - catalog gc-ai-strategy metadata title
    - catalog gc-ai-strategy metadata remarks
    - catalog gc-ai-principles metadata title
    - catalog gc-ai-principles metadata remarks
    - ui fr.toml home.impact
    - ui fr.toml home.drafts
    - ui fr.toml impact.intro
    - ui fr.toml impact.catalog
    - ui fr.toml impact.n_controls
    - ui fr.toml impact.controls
    - ui fr.toml impact.controls_caption
    - ui fr.toml impact.control
    - ui fr.toml impact.controls_affected
    - ui fr.toml log.trust_legend
    - ui fr.toml log.source.file
    - ui fr.toml log.verified_detail
    - ui fr.toml log.checkpoints
    - ui fr.toml log.checkpoints_intro
    - ui fr.toml log.checkpoints_caption
    - ui fr.toml log.state.none
    - ui fr.toml impact.task_title
    - ui fr.toml problem.truncated
    - ui fr.toml problem.checkpoint-hash-mismatch
    - ui fr.toml drafts.intro
    - ui fr.toml drafts.not_reviewed
    - ui fr.toml drafts.kind.edit
    - ui fr.toml drafts.kind.new
    - ui fr.toml drafts.kind.retire
    - ui fr.toml drafts.current
    - ui fr.toml drafts.no_current
    - ui fr.toml drafts.reference_text
    - ui fr.toml drafts.retire_text
    - ui fr.toml drafts.check_type
    - ui fr.toml drafts.proposed_id
    - ui fr.toml drafts.edit_hint
    - ui fr.toml drafts.error.languages-differ
    - ui fr.toml drafts.error.id-used
    - ui fr.toml drafts.error.source-date
    - ui fr.toml drafts.error.stale-links
    - ui fr.toml drafts.error.no-check-type
    - ui fr.toml drafts.error.not-new
    - ui fr.toml impact.catalog_change
    - ui fr.toml decide.conflict.wrote-facts
    - ui fr.toml service.control-centre
    - ui fr.toml home.monitoring
    - ui fr.toml monitoring.intro
    - ui fr.toml note.monitoring-mapping
    - ui fr.toml monitoring.checks
    - ui fr.toml monitoring.checks_hint
    - ui fr.toml monitoring.checks_caption
    - ui fr.toml monitoring.col.check
    - ui fr.toml drafts.preview_intro
    - ui fr.toml home.frameworks
    - ui fr.toml frameworks.intro
    - ui fr.toml frameworks.col.source
    - ui fr.toml frameworks.col.target
    - ui fr.toml frameworks.rollups
    - ui fr.toml frameworks.rollups_intro
    - ui fr.toml frameworks.col.rollup
    - ui fr.toml frameworks.rollup_targets
    - ui fr.toml frameworks.related
    - ui explanations.fr.toml reason.control-changed
    - ui explanations.fr.toml reason.control-added
    - ui explanations.fr.toml maintenance.unmapped-changed
    - ui explanations.fr.toml maintenance.unmapped-split
    - ui explanations.fr.toml maintenance.unmapped-merge
    - ui explanations.fr.toml maintenance.removed-no-control
    - ui explanations.fr.toml maintenance.unmapped-added
    - ui explanations.fr.toml maintenance.control-retired
    - ui explanations.fr.toml excluded.no-profile
    - ui explanations.fr.toml excluded.no-affected-control
    - ui explanations.fr.toml excluded.not-applicable-level
    - ui explanations.fr.toml excluded.assessed-once-per-tenant
    - ui explanations.fr.toml task.title
    - ui explanations.fr.toml task.intro
    - ui explanations.fr.toml field.prop:hub:check-type
    - ui explanations.fr.toml task.intro.monitoring
    - ui messages.fr.toml rule.met
    - ui messages.fr.toml rule.missing
    - ui messages.fr.toml rule.not-applicable
    - ui messages.fr.toml rule.no-rule
    - ui messages.fr.toml monitoring.no-mapping
    - ui messages.fr.toml monitoring.unverified
    - ui messages.fr.toml applicability.level
    - ui messages.fr.toml applicability.condition
    - ui messages.fr.toml applicability.missing
    - ui messages.fr.toml rollup.derived
    - rules gc-ai-strategy.rules.toml STRAT-EXP-03
    - video scene 3 narration
    - video scene 7 narration
  English mentions the term but the French uses none of ['contrôle'] in 19 place(s):
    - ui fr.toml home.log: "vérifier que le registre des décisions n'a pas été modifié"
    - ui fr.toml log.verify_heading: 'Vérifier le registre'
    - ui fr.toml assessment.flagged_detail: "Il a été traité comme des données, jamais comme des instructions, et ne peut pas être le seul appui d'un verdict « respe"
    - ui fr.toml drafts.flag_hint.obligation-mismatch: "L'obligation de l'ébauche ne correspond pas à celle que le code ordinaire trouve dans la nouvelle disposition. Vérifiez-"
    - ui fr.toml decide.error_provenance: "La décision n'a pas été consignée : le carrefour n'a pas pu vérifier l'absence de conflit d'intérêts pour le moment. Rée"
    - ui fr.toml monitoring.notice.threshold-failed: "Le seuil n'a pas été enregistré (vérifiez le nombre, et que vous êtes l'administrateur de ce groupe)."
    - ui fr.toml monitoring.notice.upload-failed: "Le fichier n'a pas été consigné (vérifiez ses colonnes et ses valeurs)."
    - ui fr.toml recheck.heading: "Nouvel examen à l'aveugle"
    - ui fr.toml recheck.intro: 'Un échantillon des constatations acceptées la semaine dernière, pour un second avis. Vous ne voyez pas la première décis'
    - ui fr.toml rollout.notice.recheck-refused: 'Non consigné : vous avez pris la première décision, ou fourni les preuves de ce système, ou le nouvel examen est déjà fa'
    - ui fr.toml fix.heading: 'Nouvelle vérification après la correction'
    - ui fr.toml fix.not_proposed: "Aucune fermeture n'est proposée : la nouvelle vérification n'est pas respectée avec une confiance suffisante."
    - ui fr.toml notice.recheck-failed: "Preuves téléversées; la nouvelle vérification n'a pas pu s'exécuter (réessayez plus tard)."
    - ui explanations.fr.toml maintenance.monitoring-unknown-control: "Dépassement de seuil pour {control}, qui ne figure pas dans cette version du catalogue : vérifiez l'association des mesu"
    - ui notifications.fr.toml monitoring.breach.body: "{system} : {measures} hors du seuil fixé pour le système. Une constatation pour {checks} est dans la file d'examen."
    - ui notifications.fr.toml closure.proposed.title: 'Fermeture proposée : {system} {check}'
    - ui notifications.fr.toml closure.proposed.body: 'Après les preuves de correction, la nouvelle vérification de {check} pour {system} est respectée. Une personne doit conf'
    - ui notifications.fr.toml recheck.assigned.title: "Nouvel examen à l'aveugle attribué : {count} constatation(s)"
    - ui notifications.fr.toml recheck.disagreement.title: "Désaccord au nouvel examen à l'aveugle"

### T-031 'finding' -> 'constat'
- Likely: variants in use: 'constat'
  'constat' in 2 place(s):
    - catalog dadm-section6 DADM-6.3.3.1 statement
    - video scene 6 narration
  English mentions the term but the French uses none of ['constat'] in 46 place(s):
    - ui fr.toml home.review: 'examiner les constatations classées et consigner une décision'
    - ui fr.toml home.ai: "Aucun modèle d'IA n'est encore utilisé : les constatations sont provisoires jusqu'à ce que le moteur d'évaluation existe"
    - ui fr.toml impact.n_findings: 'Constatations à examiner'
    - ui fr.toml impact.forecast_total: "{findings} constatations × {minutes} minutes = {hours} heures d'examen."
    - ui fr.toml review.intro: 'Les constatations qui attendent une personne, les plus urgentes en premier. Ouvrez-en une, consultez les preuves et cons'
    - ui fr.toml review.total: '{n} constatations attendent une décision.'
    - ui fr.toml review.caption: 'Constatations ouvertes, classées'
    - ui fr.toml review.empty: "Aucune constatation n'attend de décision."
    - ui fr.toml finding.title: 'Constatation'
    - ui fr.toml finding.ai_note: "Un modèle d'IA ne fait que rédiger une ébauche; une personne décide. Cette constatation est provisoire jusqu'à ce que le"
    - ui fr.toml finding.history: 'Décisions sur cette constatation'
    - ui fr.toml action.accept.hint: "La constatation est exacte; rien d'autre à faire."
    - ui fr.toml action.accept-with-remediation.hint: "La constatation est exacte; ajoute un élément au plan d'action et une tâche de mesures correctives."
    - ui fr.toml action.reject.hint: "La constatation est erronée ou ne s'applique pas."
    - ui fr.toml action.request-more-evidence.hint: 'Envoie une demande de preuves au responsable du système; la constatation reste dans la file.'
    - ui fr.toml log.finding: 'Constatation'
    - ui fr.toml finding.placeholder_rationale: "Constatation provisoire : le moteur d'évaluation n'existe pas encore. Aucun verdict automatisé; un examinateur décide à "
    - ui fr.toml assessment.none: "Aucune évaluation pour l'instant : cette constatation est provisoire."
    - ui fr.toml assessment.run: 'Évaluer cette constatation'
    - ui fr.toml assessment.run_hint: "Le moteur d'évaluation propose un verdict à partir des preuves; la constatation reste ouverte pour votre décision."
    - ui fr.toml notice.assess-failed: "Le moteur d'évaluation n'a pas pu évaluer cette constatation."
    - ui fr.toml decide.error_conflict: "Conflit d'intérêts : vous ne pouvez pas trancher cette constatation, car vous avez fourni pour ce système"
    - ui fr.toml monitoring.intro: 'Les équipes fournissent les valeurs mesurées (MLflow ou téléversement CSV); le carrefour compare chacune au seuil fixé p'
    - ui fr.toml drafts.preview_intro: 'La publication de cette version crée {findings} constatation(s) à examiner pour {systems} système(s), à partir de {contr'
    - ui fr.toml drafts.preview_levels: "Constatations par niveau d'incidence"
    - ui fr.toml rollout.summary: "{tenant} : {findings} constatation(s) ouverte(s) demandent {hours} heures d'examen, plus que la capacité hebdomadaire de"
    - ui fr.toml rollout.wave: "Vague {n} : {count} constatation(s) (niveaux d'incidence {levels}); échéances reportées de {days} jour(s)"
    - ui fr.toml batch.rule: "Seules les constatations respectées avec une confiance d'au moins {confidence} aux niveaux d'incidence {levels} peuvent "
    - ui fr.toml batch.accept: 'Accepter les constatations sélectionnées'
    - ui fr.toml rollout.notice.batch-accepted: '{accepted} constatation(s) acceptée(s), chacune avec son propre enregistrement; {skipped} écartée(s) (non admissible ou '
    - ui fr.toml rollout.notice.batch-failed: "Rien n'a été accepté : sélectionnez au moins une constatation admissible."
    - ui fr.toml recheck.intro: 'Un échantillon des constatations acceptées la semaine dernière, pour un second avis. Vous ne voyez pas la première décis'
    - ui fr.toml action.confirm-closure.hint: 'La correction est vérifiée : la constatation est fermée et son élément du POA&M est terminé.'
    - ui fr.toml action.reject-closure.hint: 'La correction ne suffit pas : la constatation attend de nouveau une correction (expliquez pourquoi).'
    - ui fr.toml fix.result: "Le moteur d'évaluation a revérifié cette constatation après les preuves de correction : {verdict} (confiance {confidence"
    - ui fr.toml notice.rechecked: 'Preuves téléversées et constatation revérifiée.'
    - ui fr.toml frameworks.intro: "Un second cadre est chargé comme n'importe quel catalogue. Une table de correspondance indique quel contrôle se rattache"
    - ui explanations.fr.toml maintenance.control-retired: "Contrôle retiré : fermer les constatations ouvertes qui s'y rapportent"
    - ui notifications.fr.toml findings.created.title: '{count} nouvelle(s) constatation(s) à examiner'
    - ui notifications.fr.toml findings.created.body: "Rapport {report} : {count} constatation(s) pour {systems} attendent la décision d'un réviseur."
    - ui notifications.fr.toml monitoring.breach.body: "{system} : {measures} hors du seuil fixé pour le système. Une constatation pour {checks} est dans la file d'examen."
    - ui notifications.fr.toml rollout.proposed.title: 'Déploiement échelonné proposé : {count} constatation(s) en {waves} vague(s)'
    - ui notifications.fr.toml finding.past-due.title: 'En retard : {count} constatation(s)'
    - ui notifications.fr.toml finding.past-due.body: '{count} constatation(s) ont dépassé leur échéance sans décision (la plus ancienne : {oldest}). Signalé au responsable de'
    - ui notifications.fr.toml recheck.assigned.title: "Nouvel examen à l'aveugle attribué : {count} constatation(s)"
    - ui notifications.fr.toml recheck.assigned.body: "{count} constatation(s) acceptée(s) de la semaine {week} ont été tirées pour un second examen, à l'aveugle."

### T-032 'evidence' -> 'élément de preuve'
- Likely: variants in use: 'élément de preuve'
  'élément de preuve' in 2 place(s):
    - video scene 6 narration
    - video scene 8 narration
  English mentions the term but the French uses none of ['élément de preuve'] in 47 place(s):
    - ui fr.toml home.settings: "fixer l'étiquette de résidence des données de chaque groupe responsable et la durée de conservation de ses preuves (admi"
    - ui fr.toml review.intro: 'Les constatations qui attendent une personne, les plus urgentes en premier. Ouvrez-en une, consultez les preuves et cons'
    - ui fr.toml finding.evidence: 'Preuves attendues'
    - ui fr.toml decide.annotation_hint: "Obligatoire pour rejeter, demander d'autres preuves ou remplacer le verdict."
    - ui fr.toml action.request-more-evidence: "Demander d'autres preuves"
    - ui fr.toml action.request-more-evidence.hint: 'Envoie une demande de preuves au responsable du système; la constatation reste dans la file.'
    - ui fr.toml state.awaiting-evidence: 'En attente de preuves'
    - ui fr.toml effect.evidence_task: 'Demande de preuves'
    - ui fr.toml finding.placeholder_rationale: "Constatation provisoire : le moteur d'évaluation n'existe pas encore. Aucun verdict automatisé; un examinateur décide à "
    - ui fr.toml assessment.cited: 'Preuve citée'
    - ui fr.toml assessment.flagged: 'Un texte ressemblant à des instructions a été trouvé dans {n} passage(s) de preuve.'
    - ui fr.toml assessment.run_hint: "Le moteur d'évaluation propose un verdict à partir des preuves; la constatation reste ouverte pour votre décision."
    - ui fr.toml evidence.heading: 'Preuves'
    - ui fr.toml evidence.caption: 'Preuves pour {system}'
    - ui fr.toml evidence.none: "Aucune preuve n'a été téléversée pour ce système."
    - ui fr.toml evidence.upload_label: 'Ajouter un fichier de preuve'
    - ui fr.toml notice.uploaded: 'Le fichier de preuve a été enregistré.'
    - ui fr.toml notice.upload-failed: "Le fichier de preuve n'a pas pu être enregistré."
    - ui fr.toml evidence.delete_label: 'Supprimer le fichier de preuves {file}'
    - ui fr.toml notice.deleted: 'Le fichier de preuves a été supprimé. La suppression est consignée dans le journal des accès du groupe.'
    - ui fr.toml notice.delete-failed: "Le fichier de preuves n'a pas pu être supprimé."
    - ui fr.toml decide.conflict.uploaded-evidence: 'des preuves (vous avez téléversé des fichiers de preuve);'
    - ui fr.toml settings.intro: 'Où les données de chaque groupe responsable peuvent être conservées, et combien de temps les preuves sont gardées avant '
    - ui fr.toml settings.retention: 'Conserver les preuves pendant (jours)'
    - ui fr.toml settings.retention_hint: 'Entre {min} et {max} jours. Les preuves plus anciennes sont supprimées par la tâche de conservation; les décisions et le'
    - ui fr.toml accesslog.intro: "Qui a consulté les preuves d'un groupe ou effectué une action administrative, tel que consigné par chaque service. Chaqu"
    - ui fr.toml accesslog.cutoff: 'Preuves téléversées avant le'
    - ui fr.toml access.action.evidence.list: 'A listé les fichiers de preuves'
    - ui fr.toml access.action.evidence.read: 'A consulté un fichier de preuves'
    - ui fr.toml access.action.evidence.search: 'A cherché dans les preuves'
    - ui fr.toml access.action.evidence.upload: 'A téléversé une preuve'
    - ui fr.toml access.action.evidence.delete: 'A supprimé une preuve'
    - ui fr.toml access.action.provenance.read: "A vérifié qui a fourni les preuves (conflit d'intérêts)"
    - ui fr.toml access.action.retention.delete: 'A supprimé une preuve (conservation)'
    - ui fr.toml home.access-log: "voir qui a consulté les preuves d'un groupe ou modifié ses paramètres, chaque chaîne étant vérifiée"
    - ui fr.toml recheck.evidence: 'Preuves demandées : {what}'
    - ui fr.toml rollout.notice.recheck-refused: 'Non consigné : vous avez pris la première décision, ou fourni les preuves de ce système, ou le nouvel examen est déjà fa'
    - ui fr.toml fix.result: "Le moteur d'évaluation a revérifié cette constatation après les preuves de correction : {verdict} (confiance {confidence"
    - ui fr.toml notice.rechecked: 'Preuves téléversées et constatation revérifiée.'
    - ui fr.toml notice.recheck-failed: "Preuves téléversées; la nouvelle vérification n'a pas pu s'exécuter (réessayez plus tard)."
    - ui fr.toml frameworks.rollups_intro: "Un contrôle de regroupement n'a pas de preuves propres : son statut découle des contrôles qu'il regroupe (non respecté s"
    - ui fr.toml frameworks.related: 'Contrôles liés : une même preuve peut servir aux deux'
    - ui explanations.fr.toml task.intro: 'Changement de règle : {trigger}. Réévaluez les contrôles ci-dessous et joignez les preuves.'
    - ui messages.fr.toml reason.no-evidence: 'aucun passage de preuve ne correspond encore à cette exigence.'
    - ui messages.fr.toml reason.no-citation: "le modèle n'a cité aucun passage de preuve."
    - ui messages.fr.toml reason.flagged-in-context: "un texte ressemblant à des instructions a été trouvé dans les preuves fournies au modèle (injection d'invite possible); "
    - ui notifications.fr.toml closure.proposed.body: 'Après les preuves de correction, la nouvelle vérification de {check} pour {system} est respectée. Une personne doit conf'

### T-033 'remediation plan' -> "plan d'action et des jalons / PAJ"
- Verify: variants in use: "plan d'action et des jalons"
  "plan d'action et des jalons" in 1 place(s):
    - video scene 6 narration
  English mentions the term but the French uses none of ["plan d'action et des jalons", 'PAJ'] in 1 place(s):
    - ui fr.toml action.confirm-closure.hint: 'La correction est vérifiée : la constatation est fermée et son élément du POA&M est terminé.'

### T-035 'reviewer' -> 'examinateur / examinatrice'
- Likely: variants in use: 'examinateur'
  'examinateur' in 4 place(s):
    - ui fr.toml log.reviewer
    - ui fr.toml finding.placeholder_rationale
    - video scene 4 narration
    - video scene 6 narration
  English mentions the term but the French uses none of ['examinateur', 'examinatrice'] in 8 place(s):
    - ui fr.toml impact.forecast: "Prévision des heures d'examen"
    - ui fr.toml impact.forecast_total: "{findings} constatations × {minutes} minutes = {hours} heures d'examen."
    - ui fr.toml role.reviewer: 'réviseur'
    - ui fr.toml drafts.error.role: 'Votre rôle ne le permet pas : seul un agent de gouvernance approuve ou rejette, et seuls les réviseurs et les agents de '
    - ui fr.toml drafts.preview_intro: 'La publication de cette version crée {findings} constatation(s) à examiner pour {systems} système(s), à partir de {contr'
    - ui fr.toml rollout.summary: "{tenant} : {findings} constatation(s) ouverte(s) demandent {hours} heures d'examen, plus que la capacité hebdomadaire de"
    - ui notifications.fr.toml findings.created.body: "Rapport {report} : {count} constatation(s) pour {systems} attendent la décision d'un réviseur."
    - ui notifications.fr.toml recheck.disagreement.body: "Le verdict à l'aveugle d'un second réviseur diffère de la première décision (semaine {week}). Pour le responsable de la "

### T-036 'impact report' -> "rapport d'incidence"
- Likely: variants in use: "rapport d'incidence", 'incidence', "niveau d'incidence"
  "rapport d'incidence" in 4 place(s):
    - ui fr.toml nav.impact
    - ui fr.toml impact.title
    - ui fr.toml drafts.see_impact
    - video scene 4 title
  'incidence' in 43 place(s):
    - catalog dadm-section6 group dadm-6.1 title
    - catalog dadm-section6 DADM-6.1.1-A statement
    - catalog dadm-section6 DADM-6.1.2 statement
    - catalog dadm-section6 DADM-6.3.3 statement
    - catalog dadm-section6 DADM-6.3.3.1 statement
    - catalog aia metadata title
    - catalog aia group aia-tool title
    - catalog aia AIA-TOOL-02 statement
    - catalog aia group aia-appendix-c title
    - catalog aia AIA-C-APPROVAL statement
    - catalog gc-ai-strategy STRAT-EXP-01 statement
    - catalog gc-ai-principles GP-10 statement
    - ui fr.toml nav.impact
    - ui fr.toml policy.next
    - ui fr.toml impact.title
    - ui fr.toml impact.show
    - ui fr.toml impact.systems
    - ui fr.toml impact.systems_caption
    - ui fr.toml impact.level
    - ui fr.toml gap.impact_level
    - ui fr.toml review.ranking_text
    - ui fr.toml inventory.intro
    - ui fr.toml drafts.see_impact
    - ui fr.toml impact.catalog_change
    - ui fr.toml drafts.preview_levels
    - ui fr.toml rollout.summary
    - ui fr.toml rollout.wave
    - ui fr.toml batch.rule
    - ui explanations.fr.toml excluded.not-applicable-level
    - ui explanations.fr.toml due.basis
    - ui explanations.fr.toml due.unknown-level
    - ui messages.fr.toml applicability.level
    - ui messages.fr.toml applicability.fact.impact_level
    - rules aia.rules.toml fact production_approval_level_ok
    - rules dadm-section6.rules.toml fact impact_level
    - rules dadm-section6.rules.toml fact impacts_log_kept
    - rules dadm-section6.rules.toml fact production_approval_level_ok
    - rules dadm-section6.rules.toml DADM-6.1.2
    - rules dadm-section6.rules.toml DADM-6.3.3
    - rules dadm-section6.rules.toml DADM-6.3.6-B
    - video scene 4 title
    - video scene 4 narration
    - video scene 5 narration
  "niveau d'incidence" in 23 place(s):
    - catalog dadm-section6 DADM-6.1.2 statement
    - catalog aia AIA-TOOL-02 statement
    - catalog aia group aia-appendix-c title
    - catalog aia AIA-C-APPROVAL statement
    - ui fr.toml impact.systems_caption
    - ui fr.toml impact.level
    - ui fr.toml gap.impact_level
    - ui fr.toml review.ranking_text
    - ui fr.toml drafts.preview_levels
    - ui fr.toml rollout.wave
    - ui fr.toml batch.rule
    - ui explanations.fr.toml excluded.not-applicable-level
    - ui explanations.fr.toml due.basis
    - ui explanations.fr.toml due.unknown-level
    - ui messages.fr.toml applicability.level
    - ui messages.fr.toml applicability.fact.impact_level
    - rules aia.rules.toml fact production_approval_level_ok
    - rules dadm-section6.rules.toml fact impact_level
    - rules dadm-section6.rules.toml fact production_approval_level_ok
    - rules dadm-section6.rules.toml DADM-6.1.2
    - rules dadm-section6.rules.toml DADM-6.3.6-B
    - video scene 4 narration
    - video scene 5 narration

### T-037 'golden set' -> 'jeu de référence'
- Verify: variants in use: none
  English mentions the term but the French uses none of ['jeu de référence'] in 5 place(s):
    - catalog dadm-section6 metadata title: 'Directive sur la prise de décisions automatisée — contrôles de la section 6 (ensemble de référence)'
    - catalog psd metadata title: "Politique sur les services et le numérique - contrôles pour les systèmes d'IA (ensemble de référence)"
    - catalog aia metadata title: "Évaluation de l'incidence algorithmique et annexe C - contrôles (ensemble de référence)"
    - catalog gc-ai-strategy metadata title: "Stratégie en matière d'IA pour la fonction publique fédérale - contrôles (ensemble de référence)"
    - catalog gc-ai-principles metadata title: "Principes directeurs pour l'utilisation de l'IA au gouvernement - contrôles (ensemble de référence)"

