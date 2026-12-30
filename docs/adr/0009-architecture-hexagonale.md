# Architecture hexagonale et sens des dépendances

Status: accepted

## Contexte

L'exporteur lit DataHub, traduit en HealthDCAT-AP, puis écrit un fichier ou envoie au Catalogue
HDH. Ces deux systèmes changent sans nous : versions de DataHub (ADR-0004), API du HDH qui sera
remplacée par celle de la PDS (#223). La traduction, elle, doit rester testable sans réseau.

La revue du 2026-12-30 a constaté que le code suivait déjà pour l'essentiel l'architecture
hexagonale (*ports and adapters*), sans que ce soit écrit ni vérifié. Des fuites s'étaient
installées sans être vues : le pipeline chargeait `httpx`, la configuration et les définitions de SP
dépendaient de parties sans rapport, un type du client DataHub sortait de `reader/graph.py`. Les
tickets #359 à #363 les ont fermées.

## Décisions

1. **Le cœur ne connaît que des interfaces.** Le pipeline et la vérification orchestrent la
   traduction. Ils ne connaissent DataHub et le HDH que par deux ports, décrits dans les termes de
   l'exporteur :

   | Port | Adapter de production | Autres adapters |
   |---|---|---|
   | `DataHubSource` (`reader/graph.py`) | `DataHubServerSource` | instantané (`reader/snapshot.py`), double de test |
   | `HdhCatalog` (`hdh_catalog.py`) | `HdhClient` (`emit/hdh_client.py`) | `InMemoryHdhCatalog`, dans les tests |

   ```
   cli ──→ assembly ──→ adapters de production
    │                        │ répondent à
    └────→ pipeline ──→ DataHubSource, HdhCatalog
             └──→ reader → pivot → mapping → validate
   ```

   Le stockage du registre des envois suit le même principe, à l'intérieur d'`emit` : l'interface
   `Storage`, en local ou sur S3.

2. **Un port dit aussi ce qu'un échec interrompt** : le jeu en cours ou toute la commande. Ce
   contrat est dans sa docstring. L'erreur que le cœur attrape ne vient jamais de l'adapter :
   `HdhCatalogError` est définie avec le port, et une lecture illisible de DataHub est une
   `ValueError`. Un adapter peut en dériver des erreurs plus précises.

3. **Les adapters de production sont construits à un seul endroit**, `assembly.py`, qui ne décide de
   rien. La CLI résout la configuration (`config.py`), affiche, choisit le code de sortie, et
   remplace DataHub par un instantané si l'utilisateur le demande.

4. **Un port se justifie par deux adapters réels**, dont un de test. Pas d'interface devant une
   bibliothèque que l'on ne compte pas remplacer : rdflib et pyshacl sont utilisés directement, y
   compris dans le cœur.

5. **Le sens des dépendances est une liste de ce qui est permis**, par partie du paquet. Elle est
   dans `tests/unit/test_dependencies.py`, seule source : cet ADR ne la recopie pas. Elle vaut aussi
   pour les imports différés et ceux réservés aux types, et n'a aucune exception. Une partie absente
   de la liste fait échouer le test, comme une permission devenue inutile. Seuls le pipeline, la
   vérification et la CLI ont une ligne ouverte : tout, sauf des parties nommées.

   Deux imports sont réservés à un seul module, ce qui protège les deux ports : `datahub` à
   `reader/graph.py` (ADR-0004 § 4), et le client HTTP du HDH à `assembly.py`.

   Étendre la liste est une décision d'architecture : la PR dit pourquoi.

6. **La liste est vérifiée par [PyTestArch](https://zyskarch.github.io/pytestarch/)**, un équivalent
   d'ArchUnit pour Python, avec les autres tests. C'est une dépendance de développement seulement.

## Choix de l'outil

Essais du 2026-12-30, sur une copie du code où des fautes ont été introduites :

| Faute | PyTestArch 5.1.1 | Tach 0.35.3 | import-linter 2.18 |
|---|---|---|---|
| Import interdit : direct, différé, relatif, réservé aux types | oui | oui | oui |
| `datahub` importé hors de `reader/graph.py` | oui | non | oui |
| Permission devenue inutile | oui | oui | non |
| Partie absente de la liste | non, notre test s'en charge | oui | si elle importe une partie protégée |

PyTestArch s'écrit en Python, dans un test : ce qu'il ne vérifie pas seul s'ajoute à côté, sans
fichier de configuration ni étape de CI en plus. En contrepartie, quelques fonctions du test
traduisent la liste en règles, et ses messages nomment le module et l'import, mais pas la ligne.

## Options écartées

- **Des dossiers `domain/`, `ports/` et `adapters/`** : les parties actuelles suivent les étapes de
  la traduction, plus parlantes ici. La liste des dépendances protège les
  mêmes frontières.
- **Des types neutres à la place des aspects DataHub** dans le reader : il faudrait recopier une
  grande partie du modèle de DataHub, pour un seul système source.
- **Une cible d'envoi générique**, avant l'ouverture à d'autres catalogues (#132) : on ne connaît pas
  encore la seconde cible.
- **Un conteneur d'injection de dépendances** : deux fonctions suffisent.
- **Un contrôle écrit entièrement à la main**, sur l'arbre syntaxique : c'était le plan de #362. Il
  faudrait maintenir nous-mêmes la résolution des imports.

## Conséquences

- Remplacer l'API du HDH par celle de la PDS demande un nouvel adapter de `HdhCatalog`, sans toucher
  au pipeline tant que les quatre opérations suffisent.
- Une nouvelle partie du paquet doit être ajoutée à la liste avec ses dépendances.
- PyTestArch ajoute `networkx` à l'environnement de développement. S'il n'était plus maintenu, la
  liste resterait : seule sa traduction en règles serait à refaire.
