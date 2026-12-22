# Export des assets `api` en `dcat:DataService`

L'exporteur n'exporte pas les entités DataHub `api` en `dcat:DataService`. Un asset `api`
d'un DataProduct est ignoré avec un WARNING, comme tout asset qui n'est pas un Dataset.

## Pourquoi

Une entité `api` décrit **une opération** (méthode et chemin REST, outil MCP, méthode gRPC),
pas un service : `GET /orders` et `POST /orders` sont deux entités. Un `dcat:DataService`
décrit le service, et la shape exige son `dcat:endpointURL`. Or une `api` ne porte pas l'URL
de base de son service : `restApiProperties.path` est relatif, et `apiProperties.externalUrl`
pointe vers une documentation, un registre ou un code source.

Le détail (modèle 1.9 et 1.10, entité `service`, ingestion HDH) est dans
`docs/research/datahub-1.8-dataproduct.md`, § « Assets `api` et `service` ».

## Ce qui rouvrirait la question

Un adoptant veut exposer un **`service`** DataHub (asset de DataProduct depuis le serveur
1.10) comme `dcat:accessService` d'une distribution. C'est une autre demande : elle suppose
une source pour l'URL du service et une règle pour choisir la distribution.

## Demandes antérieures

- #194 : Instruire l'export des assets api (DataHub 1.9) en dcat:DataService
