# Lab8 : Gestionnaires de contexte en Python

Travaux pratiques de programmation orientée objet en Python consacrés aux **gestionnaires de contexte** (instruction `with`) : méthodes spéciales `__enter__` et `__exit__`, outils du module `contextlib` (`@contextmanager`, `ExitStack`) et gestion fiable des ressources (fichiers, connexions, verrous).

Ce dépôt contient trois exercices :

1. **Fichiers temporaires et ressources multiples** : les trois façons d'écrire un gestionnaire de contexte, avec des extensions (base de données, verrou, reprise sur exception).
2. **Connexion et journal** : gestionnaire de connexion simulée, composition avec `ExitStack`, journal horodaté, connexions multiples et parallèles.
3. **Traitement par lot** : classe `BatchProcessor` qui lit un CSV d'opérations, les exécute et journalise chaque étape.

## Prérequis

- Python 3.8 ou supérieur
- Aucune dépendance externe (bibliothèque standard uniquement)

## Installation et exécution

```bash
git clone https://github.com/loubnaaitessabaa/Lab8.git
cd Lab8
python gestionnaires_contexte.py
python connexions.py
python batch_processor.py
```

---

## Rappel : fonctionnement de `with`

```python
with Gestionnaire() as ressource:
    ...  # bloc protégé
```

- `__enter__` est appelé en entrant dans le bloc ; sa valeur de retour est liée à la variable après `as`.
- `__exit__(exc_type, exc_val, exc_tb)` est appelé **toujours** en sortant, avec ou sans exception.
  - S'il retourne `True`, l'exception est supprimée.
  - S'il retourne `False` ou `None`, l'exception continue de se propager.
- Si `__enter__` lève lui-même une exception, `__exit__` n'est **pas** appelé : le nettoyage de ce qui a déjà été ouvert doit se faire dans `__enter__`.

---

## Exercice 1 : Fichiers temporaires et ressources multiples

### Objectif

Comprendre comment écrire des gestionnaires de contexte avec `__enter__` / `__exit__`, avec `contextlib.contextmanager` et avec `ExitStack`.

### Les trois approches

| Partie | Outil | Principe |
|---|---|---|
| 1 | Classe `TempFileWriter` | `__enter__` crée et ouvre le fichier, `__exit__` le ferme et le supprime |
| 2 | Fonction `temp_file()` avec `@contextmanager` | le code avant `yield` joue le rôle de `__enter__`, le bloc `finally` celui de `__exit__` |
| 3 | `ExitStack` | empile un nombre quelconque de ressources et les ferme dans l'ordre inverse |

### Améliorations par rapport au code de départ

- Le fichier temporaire est créé avec `tempfile.mkstemp` : un nom unique, qui n'écrase jamais un fichier existant (le nom fixe `temp.txt` risquait de détruire un fichier de l'utilisateur).
- `__exit__` utilise `try / finally` : le fichier est supprimé même si `close()` échoue.
- `unlink(missing_ok=True)` évite une erreur si le fichier a déjà disparu.
- Encodage `utf-8` explicite.

### Exemple

```python
with TempFileWriter() as f:
    f.write("Contenu temporaire\n")
# à la sortie : fichier fermé et supprimé, même en cas d'erreur dans le bloc
```

### Extensions réalisées

- **Journalisation** automatique de l'ouverture et de la fermeture (module `logging`).
- **Base de données** : `connexion_bdd()` valide la transaction en cas de succès, l'annule (`rollback`) en cas d'erreur et ferme toujours la connexion. `with sqlite3.connect(...)` seul ne ferme pas la connexion.
- **Verrou** : `verrou_avec_timeout()` acquiert un `threading.Lock` avec un délai maximal et le libère dans tous les cas.
- **Reprise sur exception** : la classe `Capturer` absorbe certaines exceptions (`__exit__` retourne `True`). Pour réessayer, on place le `with` dans une boucle, car un gestionnaire de contexte ne peut pas rejouer son bloc.

---

## Exercice 2 : Connexion et journal

### Objectif

Gérer à la fois une ressource externe (connexion simulée à un serveur) et un journal automatisé, en composant plusieurs gestionnaires avec `ExitStack`.

### Composition

```python
with ExitStack() as stack:
    log = stack.enter_context(open("log.txt", "a", encoding="utf-8"))
    conn = stack.enter_context(ConnectionManager("Serveur X"))
    log.write(f"Tâche effectuée sur {conn.service_name}\n")
```

En cas d'erreur dans le bloc, la connexion est fermée puis le fichier de log, dans cet ordre.

### Points d'attention sur le code de départ

- Dans la partie 2, la chaîne `f"..."` passée à `log.write` était coupée sur deux lignes, ce qui provoque une `SyntaxError` : la fin de ligne doit être écrite `\n` sur la même ligne.
- Dans la partie 3, l'exception `RuntimeError` n'est pas rattrapée et arrête le programme ; la démonstration l'intercepte pour vérifier que tout a bien été fermé.

### Extensions réalisées

- **`Journal`** : gestionnaire de contexte pour le fichier de log, avec horodatage automatique, niveaux (`INFO`, `ERREUR`), écriture immédiate sur disque (`flush`) et verrou pour l'écriture depuis plusieurs threads.
- **`LogMixin`** : donne à `ConnectionManager` la capacité de journaliser dans un `Journal`, ou dans la console s'il n'y en a pas.
- **Connexions multiples** : `ouvrir_connexions()` ouvre plusieurs connexions ; si la troisième échoue, les deux premières sont refermées.
- **Connexions parallèles** : exécution avec `ThreadPoolExecutor`. Chaque service est connecté puis déconnecté, y compris celui qui échoue.

### Exemple de sortie

```
[2026-12-13 14:14:32] [INFO] Connexion à Base Y établie.
[2026-12-13 14:14:32] [INFO] Déconnexion de Base Y.
[2026-12-13 14:14:32] [ERREUR] Erreur détectée : RuntimeError — Erreur de traitement
```

---

## Exercice 3 : Traitement par lot

### Objectif

Créer un gestionnaire de contexte `BatchProcessor` qui ouvre un fichier CSV d'opérations, traite chaque ligne, journalise le début et la fin de chaque traitement dans `journal.log` et garantit la fermeture des deux fichiers même en cas d'exception.

### Format du fichier CSV

Séparateur `;` et en-tête `operation;a;b` :

```
operation;a;b
addition;2;3
multiplication;4;5
division;10;4
```

Opérations disponibles : `addition`, `soustraction`, `multiplication`, `division`.

### Utilisation

```python
with BatchProcessor("operations.csv", "journal.log") as batch:
    for numero, resultat in batch.traiter():
        print(f"Ligne {numero} -> {resultat}")
```

Résultat :

```
Ligne 2 -> 5.0
Ligne 3 -> 20.0
Ligne 4 -> 2.5
```

Extrait du fichier `journal.log` :

```
[2026-12-13 14:16:44] [INFO] Début du lot (operations.csv)
[2026-12-13 14:16:44] [INFO] Ligne 2 : début ({'operation': 'addition', 'a': '2', 'b': '3'})
[2026-12-13 14:16:44] [INFO] Ligne 2 : fin, résultat = 5.0
[2026-12-13 14:16:44] [INFO] Fin du lot : 3 ligne(s) traitée(s), 0 erreur(s)
```

### Gestion des erreurs

| Situation | Comportement |
|---|---|
| Fichier CSV absent, illisible, vide, mal encodé ou colonne manquante | `LectureErreur` |
| Journal impossible à ouvrir ou à écrire | `EcritureErreur` |
| Ligne invalide (opération inconnue, opérande non numérique) ou division par zéro | erreur journalisée ; le lot s'arrête, ou continue avec `continuer_sur_erreur=True` |
| Toute exception dans le bloc `with` | « Lot interrompu » dans le journal, fichiers fermés, exception propagée |

### Choix de conception

- Le journal est ouvert avant le CSV, afin de pouvoir tracer un échec d'ouverture du CSV.
- `ExitStack` ferme les fichiers dans l'ordre inverse de leur ouverture. Si `__enter__` échoue, il nettoie lui-même ce qui a déjà été ouvert.
- Seule la **lecture** est protégée par `LectureErreur` : une erreur de traitement d'une ligne n'est pas confondue avec un problème de fichier.
- Si l'écriture du journal échoue pendant le traitement d'une exception, l'exception d'origine est conservée.
- Le traitement est une fonction interchangeable (`traitement=`) : on peut remplacer `calculer` par un simple affichage ou une autre transformation.
- Contrainte respectée : seuls `csv`, `contextlib` et `datetime` sont importés.

---

## Structure du dépôt

```
Lab8/
├── README.md
├── gestionnaires_contexte.py   # Exercice 1
├── connexions.py               # Exercice 2
└── batch_processor.py          # Exercice 3
```

Adapter les noms de fichiers à ceux présents dans le dépôt. Le programme de démonstration de l'exercice 3 crée dans le dossier courant des fichiers d'exemple (`operations.csv`, `operations_erreurs.csv`, `octets_invalides.csv`) et plusieurs fichiers de journal.

## Concepts abordés

- Protocole de gestionnaire de contexte : `__enter__`, `__exit__`, suppression ou propagation des exceptions
- `@contextmanager` et le schéma `try / yield / finally`
- `ExitStack` : composition dynamique de ressources, fermeture dans l'ordre inverse
- Nettoyage lorsque `__enter__` échoue
- Gestion explicite des erreurs de lecture et d'écriture avec des exceptions personnalisées
- Journalisation avec horodatage
- Transactions de base de données, verrous et exécution parallèle
- Lecture de fichiers CSV avec `csv.DictReader`

## Auteure

loubnaaitessabaa : https://github.com/loubnaaitessabaa

## Licence

Projet distribué sous licence MIT.
