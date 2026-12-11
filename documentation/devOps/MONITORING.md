# Monitoring et alertes

Le monitoring du projet combine plusieurs outils complémentaires. Aucun outil
ne couvre à lui seul les erreurs applicatives, les échecs de déploiement, la
disponibilité HTTP et l'état des bases PostgreSQL.

## Couverture

| Outil | Élément surveillé | Environnements |
| --- | --- | --- |
| Sentry | Exceptions Django, contexte applicatif et disponibilité HTTP | Staging et production |
| Render | Échecs de déploiement et logs d'exécution | Staging et production |
| Route `/health/` | Disponibilité de Django et Gunicorn | Staging et production |
| GitHub Actions | Tests, construction des images et pipeline CI/CD | `dev` et `main` |
| Keepalive Supabase | Connexion PostgreSQL en lecture seule | Staging et production |

## Sentry

Deux projets Sentry indépendants sont utilisés afin de ne pas mélanger les
erreurs de test avec les incidents de production. Chaque service Render possède
sa propre configuration :

```env
SENTRY_DSN=<DSN du projet correspondant>
SENTRY_ENVIRONMENT=staging
SENTRY_TRACES_SAMPLE_RATE=0.1
```

La production utilise `SENTRY_ENVIRONMENT=production` et peut conserver un taux
plus faible afin de limiter le volume de transactions. Le DSN est injecté par
Render et ne doit pas être écrit directement dans le dépôt.

L'initialisation attendue est conditionnée à la présence du DSN et désactive
l'envoi automatique de données personnelles :

```python
if SENTRY_DSN:
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=[DjangoIntegration()],
        environment=SENTRY_ENVIRONMENT,
        traces_sample_rate=SENTRY_TRACES_SAMPLE_RATE,
        send_default_pii=False,
    )
```

La capture des erreurs a été testée sur staging et production. La route
volontairement fautive `/sentry-debug/` est uniquement un outil de validation
temporaire : son retrait et la suppression de toute configuration Sentry codée
en dur doivent être fusionnés dans `dev` avant de considérer le nettoyage du
dépôt comme terminé.

## Notifications Render

Les notifications Render signalent un déploiement qui ne se termine pas
correctement. Elles ne remplacent pas Sentry : un service peut démarrer tout en
rencontrant ensuite une exception lors du traitement d'une requête.

## Contrôle de disponibilité

La sonde publique est :

```text
GET /health/
```

Elle doit répondre avec le statut HTTP `200` et le contenu :

```json
{"status": "ok"}
```

Cette route confirme que Django et Gunicorn répondent. Elle ne garantit pas que
Supabase, Brevo ou toutes les routes métier sont disponibles.

Un monitor HTTP Sentry contrôle la route de santé de production :

```text
https://weeb-backend-production.onrender.com/health/
```

Il attend une réponse HTTP `200` et envoie une alerte à l'adresse commune du
projet en cas d'échec. Le staging n'est pas surveillé en permanence afin
d'éviter les alertes liées aux tests et les requêtes inutiles.

Le pipeline CI/CD ne vérifie pas encore automatiquement `/health/` après
l'appel d'un Deploy Hook. Cette vérification reste une amélioration distincte du
monitor HTTP externe.

## Réaction à un incident

1. confirmer l'indisponibilité avec `/health/` ;
2. consulter le dernier déploiement et les logs Render ;
3. consulter l'exception et son environnement dans Sentry ;
4. vérifier la CI et le SHA de l'image Docker déployée ;
5. vérifier Supabase si l'erreur concerne PostgreSQL ;
6. si nécessaire, redéployer un tag Docker SHA précédemment validé ;
7. vérifier de nouveau `/health/` et les parcours critiques.

## Limites connues

- le monitor HTTP ne teste pas tous les parcours métier ni toutes les
  dépendances ;
- `/health/` ne teste volontairement pas PostgreSQL ou Brevo ;
- le rollback vers un tag SHA est prévu mais doit encore être testé et
  documenté de bout en bout ;
- le responsable du traitement des alertes et la procédure d'escalade restent
  à formaliser.
