#!/usr/bin/env bash
# T140: crea en Google Cloud todo lo que necesita la API de ThinkIT. Se corre UNA vez, en Cloud Shell
# (la terminal del navegador de console.cloud.google.com), con el proyecto de Google Cloud ya creado y
# con la cuenta de facturación de los créditos asociada.
#
#   bash crear_en_gcp.sh ID-DEL-PROYECTO
#
# Qué crea (si ya existe, lo deja como está; se puede volver a correr sin problema):
#   1. Activa las APIs de Cloud Run, Cloud SQL, Artifact Registry, Secret Manager e IAM.
#   2. Artifact Registry "thinkit": donde GitHub sube la imagen Docker de la API.
#   3. Cloud SQL "thinkit-db": PostgreSQL 16, la máquina más chica (db-f1-micro), con respaldo diario.
#      Base "ideator" y usuario "ideator" con una clave aleatoria (no hay que anotarla).
#   4. Secret Manager: DATABASE_URL, SECRET_KEY, ANTHROPIC_API_KEY, GOOGLE_CLIENT_ID y GOOGLE_CLIENT_SECRET.
#      Las tres últimas las pide el script; se pegan y no se ven en pantalla.
#   5. Cuenta de servicio "thinkit-api": con la que corre la API (lee los secretos y se conecta a Cloud SQL).
#   6. Cuenta de servicio "thinkit-deploy" + Workload Identity Federation: deja que GitHub Actions publique
#      SOLO desde el repositorio N-Klenner/ProyectoProgra, sin guardar ninguna clave en GitHub.
# Al final imprime los cuatro valores que van en GitHub (Settings > Secrets and variables > Actions > Variables).
set -euo pipefail

PROYECTO="${1:-}"
REGION="${REGION:-southamerica-west1}"          # Santiago de Chile
REPO_GITHUB="${REPO_GITHUB:-N-Klenner/ProyectoProgra}"
INSTANCIA="thinkit-db"
REPOSITORIO="thinkit"
CUENTA_API="thinkit-api"
CUENTA_DEPLOY="thinkit-deploy"

if [[ -z "$PROYECTO" ]]; then
  echo "Uso: bash crear_en_gcp.sh ID-DEL-PROYECTO   (el ID aparece en la página principal de la consola)"
  exit 1
fi

paso() { echo; echo "==> $*"; }

paso "Proyecto $PROYECTO, región $REGION"
gcloud config set project "$PROYECTO" >/dev/null
NUMERO=$(gcloud projects describe "$PROYECTO" --format='value(projectNumber)')
SA_API="$CUENTA_API@$PROYECTO.iam.gserviceaccount.com"
SA_DEPLOY="$CUENTA_DEPLOY@$PROYECTO.iam.gserviceaccount.com"
CONEXION="$PROYECTO:$REGION:$INSTANCIA"

paso "1/6 Activando las APIs (tarda 1 o 2 minutos)"
gcloud services enable run.googleapis.com sqladmin.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  cloudresourcemanager.googleapis.com

paso "2/6 Artifact Registry ($REPOSITORIO)"
if ! gcloud artifacts repositories describe "$REPOSITORIO" --location="$REGION" >/dev/null 2>&1; then
  gcloud artifacts repositories create "$REPOSITORIO" --repository-format=docker --location="$REGION" \
    --description="Imágenes de la API de ThinkIT"
else
  echo "Ya existe."
fi

paso "3/6 Cloud SQL ($INSTANCIA). La primera vez tarda entre 5 y 15 minutos: no cierres la pestaña"
if ! gcloud sql instances describe "$INSTANCIA" >/dev/null 2>&1; then
  gcloud sql instances create "$INSTANCIA" \
    --database-version=POSTGRES_16 --edition=enterprise --tier=db-f1-micro \
    --region="$REGION" --storage-size=10 --availability-type=zonal \
    --backup-start-time=08:00 --deletion-protection
else
  echo "Ya existe."
fi
if ! gcloud sql databases describe ideator --instance="$INSTANCIA" >/dev/null 2>&1; then
  gcloud sql databases create ideator --instance="$INSTANCIA"
fi

crear_secreto() {  # nombre valor: crea el secreto o le agrega una versión nueva
  local nombre="$1" valor="$2"
  if gcloud secrets describe "$nombre" >/dev/null 2>&1; then
    printf '%s' "$valor" | gcloud secrets versions add "$nombre" --data-file=- >/dev/null
    echo "  $nombre: versión nueva"
  else
    printf '%s' "$valor" | gcloud secrets create "$nombre" --replication-policy=automatic --data-file=- >/dev/null
    echo "  $nombre: creado"
  fi
}

paso "4/6 Secretos"
if ! gcloud sql users list --instance="$INSTANCIA" --format='value(name)' | grep -qx ideator \
   || ! gcloud secrets describe thinkit-database-url >/dev/null 2>&1; then
  CLAVE_BD=$(openssl rand -hex 24)   # solo letras y números: va dentro de la URL sin escaparla
  if gcloud sql users list --instance="$INSTANCIA" --format='value(name)' | grep -qx ideator; then
    gcloud sql users set-password ideator --instance="$INSTANCIA" --password="$CLAVE_BD"
  else
    gcloud sql users create ideator --instance="$INSTANCIA" --password="$CLAVE_BD"
  fi
  crear_secreto thinkit-database-url "postgresql+psycopg://ideator:$CLAVE_BD@/ideator?host=/cloudsql/$CONEXION"
else
  echo "  thinkit-database-url: ya existe (no se cambia la clave de la base)"
fi
if ! gcloud secrets describe thinkit-secret-key >/dev/null 2>&1; then
  crear_secreto thinkit-secret-key "$(openssl rand -base64 48 | tr -d '\n=+/')"
else
  echo "  thinkit-secret-key: ya existe"
fi

pedir_secreto() {  # nombre texto: lo pide solo si el secreto no existe o REEMPLAZAR=1
  local nombre="$1" texto="$2" valor
  if gcloud secrets describe "$nombre" >/dev/null 2>&1 && [[ "${REEMPLAZAR:-0}" != "1" ]]; then
    echo "  $nombre: ya existe (para cambiarlo: REEMPLAZAR=1 bash crear_en_gcp.sh $PROYECTO)"
    return
  fi
  read -r -s -p "  $texto (pega y presiona Enter; no se ve): " valor; echo
  valor=$(printf '%s' "$valor" | tr -d '[:space:]"'"'")
  if [[ -z "$valor" ]]; then echo "  Vacío: se omite $nombre. Vuelve a correr el script para agregarlo."; return; fi
  crear_secreto "$nombre" "$valor"
}
pedir_secreto thinkit-anthropic-api-key "ANTHROPIC_API_KEY (empieza con sk-ant-)"
pedir_secreto thinkit-google-client-id "GOOGLE_CLIENT_ID (termina en .apps.googleusercontent.com)"
pedir_secreto thinkit-google-client-secret "GOOGLE_CLIENT_SECRET (empieza con GOCSPX-)"

paso "5/6 Cuenta de servicio de la API ($CUENTA_API)"
if ! gcloud iam service-accounts describe "$SA_API" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$CUENTA_API" --display-name="ThinkIT API (Cloud Run)"
  sleep 10   # IAM tarda unos segundos en ver la cuenta nueva
fi
gcloud projects add-iam-policy-binding "$PROYECTO" --member="serviceAccount:$SA_API" \
  --role=roles/cloudsql.client --condition=None >/dev/null
for s in thinkit-database-url thinkit-secret-key thinkit-anthropic-api-key thinkit-google-client-id thinkit-google-client-secret; do
  if gcloud secrets describe "$s" >/dev/null 2>&1; then
    gcloud secrets add-iam-policy-binding "$s" --member="serviceAccount:$SA_API" \
      --role=roles/secretmanager.secretAccessor >/dev/null
  fi
done
echo "Lista."

paso "6/6 Publicación desde GitHub ($REPO_GITHUB) con Workload Identity Federation"
if ! gcloud iam service-accounts describe "$SA_DEPLOY" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$CUENTA_DEPLOY" --display-name="GitHub Actions publica ThinkIT"
  sleep 10
fi
for rol in roles/run.admin roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "$PROYECTO" --member="serviceAccount:$SA_DEPLOY" \
    --role="$rol" --condition=None >/dev/null
done
# Para publicar una versión que corre como thinkit-api, la cuenta de GitHub tiene que poder "actuar como" ella.
gcloud iam service-accounts add-iam-policy-binding "$SA_API" --member="serviceAccount:$SA_DEPLOY" \
  --role=roles/iam.serviceAccountUser >/dev/null
if ! gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
fi
if ! gcloud iam workload-identity-pools providers describe github --location=global --workload-identity-pool=github >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc github --location=global \
    --workload-identity-pool=github --display-name="GitHub" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='$REPO_GITHUB'"
fi
gcloud iam service-accounts add-iam-policy-binding "$SA_DEPLOY" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$NUMERO/locations/global/workloadIdentityPools/github/attribute.repository/$REPO_GITHUB" >/dev/null

echo
echo "================================================================================"
echo " Listo. Copia estos 4 valores en GitHub: repositorio $REPO_GITHUB >"
echo " Settings > Secrets and variables > Actions > pestaña Variables > New repository variable"
echo "================================================================================"
echo " GCP_PROYECTO            $PROYECTO"
echo " GCP_REGION              $REGION"
echo " GCP_PROVEEDOR_WIF       projects/$NUMERO/locations/global/workloadIdentityPools/github/providers/github"
echo " GCP_CUENTA_DESPLIEGUE   $SA_DEPLOY"
echo "================================================================================"
echo " La URL de la API (para frontend/vercel.json) será:"
echo "   https://thinkit-api-$NUMERO.$REGION.run.app"
echo " Existe recién después del primer despliegue desde GitHub (paso siguiente de la guía)."
