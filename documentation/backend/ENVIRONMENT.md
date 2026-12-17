# Gestion des secrets avec `.env`

Les secrets et les paramètres dépendants de l'environnement sont externalisés avec `python-decouple`.

Dans `weeb_backend/settings.py`, les valeurs sensibles sont lues avec :

```python
from decouple import Csv, config

SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
```

La configuration PostgreSQL est également chargée depuis l'environnement :

```python
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': config('DB_NAME'),
        'USER': config('DB_USER'),
        'PASSWORD': config('DB_PASSWORD'),
        'HOST': config('DB_HOST'),
        'PORT': config('DB_PORT', cast=int),
        'OPTIONS': {
            'sslmode': config('DB_SSLMODE', default='require'),
        },
    }
}
```

Le fichier `.env` contient les vraies valeurs locales et ne doit jamais être commit.

Le fichier `.gitignore` ignore déjà :

```text
.env
.envrc
```

Un fichier `.env.example` est fourni pour documenter les variables attendues sans exposer de secrets. Pour installer le projet, chaque développeur doit copier ce template :

```bash
cp .env.example .env
```

puis remplir ses propres valeurs locales.

Variables principales :

```env
# Configuration Django. Générer une clé différente pour chaque environnement.
SECRET_KEY=
DEBUG=True

# Trousseau AES-256-GCM des secrets TOTP : clés base64 de 32 octets.
TOTP_ENCRYPTION_KEYS={"1":"REMPLACER_PAR_UNE_CLE_BASE64_DE_32_OCTETS"}
TOTP_ENCRYPTION_ACTIVE_KEY_VERSION=1

# Connexion PostgreSQL/Supabase. Ne jamais versionner les vraies valeurs.
DB_SSLMODE=require
DB_NAME=
DB_USER=
DB_PASSWORD=
DB_HOST=
DB_PORT=5432

# URL du frontend utilisée par les liens qui doivent revenir vers l'application.
FRONTEND_URL=http://localhost:5173

# URL publique du backend utilisée pour les pages de reset password.
# Cette variable est facultative en local et déduite automatiquement sur Render.
BACKEND_URL=http://localhost:8000

# Cookies d'authentification : valeurs adaptées au développement local en HTTP.
# Sur Render HTTPS : SECURE=True et SAMESITE=None.
REFRESH_TOKEN_COOKIE_SECURE=False
REFRESH_TOKEN_COOKIE_SAMESITE=Strict

# Origines autorisées, séparées par des virgules et sans slash final.
CORS_ALLOWED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

# Adresse affichée dans les notifications de sécurité.
SUPPORT_EMAIL=projet.ggs@gmail.com

# Email transactionnel Brevo. Laisser la clé vide en local pour afficher les
# emails dans le terminal. Configurer les vraies valeurs uniquement sur Render.
BREVO_API_KEY=
BREVO_SENDER_EMAIL=
BREVO_SENDER_NAME=Weeb
BREVO_API_TIMEOUT=10

# Monitoring Sentry. Laisser le DSN vide pour désactiver l'envoi en local.
SENTRY_DSN=
SENTRY_ENVIRONMENT=local
SENTRY_TRACES_SAMPLE_RATE=0.0
```

`DB_SSLMODE=require` impose une connexion PostgreSQL chiffrée pour Supabase.
La CI utilise `DB_SSLMODE=disable` uniquement avec son service PostgreSQL
temporaire, disponible sur le réseau interne du runner GitHub. La valeur par
défaut du backend reste `require`, y compris sur Render.

`TOTP_ENCRYPTION_KEYS` est un objet JSON dont chaque entrée associe une version
à une clé AES de 32 octets encodée en base64. La version indiquée par
`TOTP_ENCRYPTION_ACTIVE_KEY_VERSION` sert aux nouveaux secrets ; les anciennes
entrées doivent rester disponibles tant que des lignes les référencent. Une clé
peut être générée avec :

```bash
python -c "import base64, secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

Les vraies clés doivent être définies dans l'environnement ou un gestionnaire
de secrets et ne doivent jamais être enregistrées dans Git ou PostgreSQL.

En local, laisser `BREVO_API_KEY` vide suffit pour utiliser automatiquement le
backend console et afficher les emails dans le terminal sans envoyer de
véritable message. Sur Render, les quatre variables
Brevo sont configurées dans l'environnement du service. La clé réelle ne doit
jamais être enregistrée dans `.env.example`, la documentation ou Git.

`SUPPORT_EMAIL` est affiché dans les emails de sécurité lorsque l'utilisateur
n'est pas à l'origine d'un changement sensible du profil. Par défaut, l'adresse
utilisée est `projet.ggs@gmail.com`.

Chaque service Render utilise son propre `SENTRY_DSN` et son propre
`SENTRY_ENVIRONMENT` (`staging` ou `production`). Aucun DSN ne doit être codé en
dur dans `settings.py`. `SENTRY_TRACES_SAMPLE_RATE` accepte une valeur comprise
entre `0.0` et `1.0` ; `0.0` désactive l'échantillonnage des transactions sans
désactiver la remontée des exceptions.
