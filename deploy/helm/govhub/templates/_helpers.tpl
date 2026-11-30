{{/* Labels every object carries. */}}
{{- define "govhub.labels" -}}
app.kubernetes.io/part-of: govhub
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end }}

{{/* The image of a component (the five service images; demo pieces reuse them). */}}
{{- define "govhub.image" -}}
{{ .root.Values.image.repository }}/{{ .image }}:{{ .root.Values.image.tag }}
{{- end }}

{{/* Pod security: OpenShift restricted-v2 and Kubernetes "restricted" compatible. No
fixed UID unless the values set one (OpenShift assigns a random one). */}}
{{- define "govhub.podSecurity" -}}
runAsNonRoot: true
{{- with .Values.podSecurity.runAsUser }}
runAsUser: {{ . }}
{{- end }}
{{- with .Values.podSecurity.runAsGroup }}
runAsGroup: {{ . }}
{{- end }}
{{- with .Values.podSecurity.fsGroup }}
fsGroup: {{ . }}
{{- end }}
seccompProfile:
  type: RuntimeDefault
{{- end }}

{{- define "govhub.containerSecurity" -}}
allowPrivilegeEscalation: false
readOnlyRootFilesystem: true
privileged: false
capabilities:
  drop: ["ALL"]
{{- end }}

{{/* Database URLs, assembled by Kubernetes from the password Secret ($(VAR) expansion),
so no password is ever in a values file. */}}
{{- define "govhub.dbPasswordEnv" -}}
- name: GOVHUB_DB_OWNER_PASSWORD
  valueFrom: {secretKeyRef: {name: {{ .Values.database.secretName }}, key: owner-password}}
- name: GOVHUB_DB_APP_PASSWORD
  valueFrom: {secretKeyRef: {name: {{ .Values.database.secretName }}, key: app-password}}
{{- end }}

{{- define "govhub.dbUrl" -}}
{{- $db := .root.Values.database -}}
postgresql+psycopg://{{ .user }}:$({{ .passwordVar }})@{{ $db.host }}:{{ $db.port }}/{{ .name }}?sslmode={{ $db.sslmode }}
{{- end }}

{{/* Keys: the component's own private key and everyone's public keys. */}}
{{- define "govhub.keyVolumes" -}}
- name: signing-key
  secret:
    secretName: {{ .root.Values.keys.secretPrefix }}{{ .issuer }}
    defaultMode: 0440
- name: trust
  configMap:
    name: {{ .root.Values.keys.trustConfigMap }}
{{- end }}

{{- define "govhub.keyMounts" -}}
- {name: signing-key, mountPath: /keys/own, readOnly: true}
- {name: trust, mountPath: /keys/trust, readOnly: true}
{{- end }}

{{- define "govhub.keyEnv" -}}
- {name: GOVHUB_SIGNING_KEY_FILE, value: /keys/own/key.pem}
- {name: GOVHUB_SIGNING_KID_FILE, value: /keys/own/key.kid}
- {name: GOVHUB_TRUST_FILE, value: /keys/trust/trust.json}
{{- end }}

{{/* Writable scratch space with a read-only root file system. */}}
{{- define "govhub.tmpVolume" -}}
- name: tmp
  emptyDir: {sizeLimit: 256Mi}
{{- end }}
