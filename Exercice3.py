import csv
from contextlib import ExitStack
from datetime import datetime


# Exceptions du domaine
class BatchError(Exception):
    """Classe de base des erreurs du traitement par lot."""


class LectureErreur(BatchError):
    """Problème de lecture (fichier absent, illisible, mal formé, mauvais encodage...)."""


class EcritureErreur(BatchError):
    """Problème d'écriture (journal inaccessible, disque plein...)."""


# Traitement simulé : chaque ligne du CSV décrit une opération
OPERATIONS = {
    "addition": lambda a, b: a + b,
    "soustraction": lambda a, b: a - b,
    "multiplication": lambda a, b: a * b,
    "division": lambda a, b: a / b,
}
COLONNES = ("operation", "a", "b")


def calculer(ligne):
    """Exécute l'opération décrite par une ligne. Lève ValueError ou ZeroDivisionError."""
    nom = (ligne.get("operation") or "").strip().lower()
    if nom not in OPERATIONS:
        raise ValueError(f"opération inconnue : {nom!r}")
    try:
        a, b = float(ligne["a"]), float(ligne["b"])
    except (TypeError, ValueError):
        raise ValueError("opérandes manquants ou non numériques") from None
    return OPERATIONS[nom](a, b)


class BatchProcessor:
    """Lit un CSV d'opérations, les exécute et journalise chaque étape.

    Les deux fichiers (CSV et journal) sont toujours refermés, quoi qu'il arrive.
    """

    def __init__(self, chemin_csv, chemin_journal="journal.log",
                 traitement=calculer, continuer_sur_erreur=False):
        self._chemin_csv = chemin_csv
        self._chemin_journal = chemin_journal
        self._traitement = traitement
        self._continuer = continuer_sur_erreur
        self._stack = None
        self._source = None
        self._journal = None
        self.resultats = []   # liste de (numéro de ligne, résultat)
        self.traitees = 0
        self.erreurs = 0

    @property
    def ferme(self):
        """True si aucun des deux fichiers n'est resté ouvert."""
        return all(f is None or f.closed for f in (self._source, self._journal))

    def _journaliser(self, niveau, message):
        try:
            self._journal.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [{niveau}] {message}\n")
            self._journal.flush()  # la trace est sur disque même si le programme plante ensuite
        except (OSError, ValueError) as e:  # ValueError : fichier déjà fermé
            raise EcritureErreur(f"Écriture impossible dans {self._chemin_journal} : {e}") from e

    def __enter__(self):
        self._stack = ExitStack()
        try:
            # Le journal est ouvert en premier pour pouvoir tracer un échec d'ouverture du CSV.
            try:
                self._journal = self._stack.enter_context(
                    open(self._chemin_journal, "a", encoding="utf-8"))
            except OSError as e:
                raise EcritureErreur(
                    f"Impossible d'ouvrir le journal {self._chemin_journal} : {e}") from e
            try:
                self._source = self._stack.enter_context(
                    open(self._chemin_csv, newline="", encoding="utf-8"))
            except OSError as e:
                self._journaliser("ERREUR", f"Ouverture impossible de {self._chemin_csv} : {e}")
                raise LectureErreur(
                    f"Impossible d'ouvrir {self._chemin_csv} : {e}") from e
            self._journaliser("INFO", f"Début du lot ({self._chemin_csv})")
        except BaseException:
            # Si __enter__ échoue, Python n'appelle PAS __exit__ : on nettoie ici.
            self._stack.close()
            raise
        return self

    def traiter(self):
        """Traite toutes les lignes du CSV et retourne la liste des résultats."""
        lecteur = csv.DictReader(self._source, delimiter=";")
        try:
            colonnes = lecteur.fieldnames
        except (OSError, csv.Error, UnicodeDecodeError) as e:
            raise LectureErreur(f"Lecture de l'en-tête impossible : {e}") from e
        if colonnes is None:
            raise LectureErreur("Le fichier CSV est vide.")
        manquantes = [c for c in COLONNES if c not in colonnes]
        if manquantes:
            raise LectureErreur(f"Colonne(s) manquante(s) dans l'en-tête : {', '.join(manquantes)}")

        iterateur = iter(lecteur)
        while True:
            try:  # seule la LECTURE est protégée ici, pas le traitement de la ligne
                ligne = next(iterateur)
            except StopIteration:
                break
            except (OSError, csv.Error, UnicodeDecodeError) as e:
                raise LectureErreur(f"Lecture impossible (ligne {lecteur.line_num}) : {e}") from e

            numero = lecteur.line_num
            self._journaliser("INFO", f"Ligne {numero} : début ({dict(ligne)})")
            try:
                resultat = self._traitement(ligne)
            except (ValueError, ZeroDivisionError) as e:
                self.erreurs += 1
                self._journaliser("ERREUR", f"Ligne {numero} : {type(e).__name__} — {e}")
                if not self._continuer:
                    raise
            else:
                self.traitees += 1
                self.resultats.append((numero, resultat))
                self._journaliser("INFO", f"Ligne {numero} : fin, résultat = {resultat}")
        return self.resultats

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            if exc_type is None:
                self._journaliser(
                    "INFO", f"Fin du lot : {self.traitees} ligne(s) traitée(s), "
                            f"{self.erreurs} erreur(s)")
            else:
                self._journaliser("ERREUR", f"Lot interrompu : {exc_type.__name__} — {exc_val}")
        except EcritureErreur:
            if exc_type is None:
                raise
            # Sinon on ignore : l'exception d'origine est plus importante que l'échec du log.
        finally:
            try:
                self._stack.close()  # ferme le CSV puis le journal, dans tous les cas
            except OSError as e:
                if exc_type is None:
                    raise EcritureErreur(f"Erreur à la fermeture des fichiers : {e}") from e
        return False  # ne jamais masquer l'exception éventuelle


def ecrire_csv(chemin, lignes):
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        csv.writer(f, delimiter=";").writerows(lignes)


def afficher_fichier(chemin):
    with open(chemin, encoding="utf-8") as f:
        print(f.read(), end="")


if __name__ == "__main__":
    EN_TETE = ["operation", "a", "b"]

    # Fichiers de démonstration (créés dans le dossier courant)
    ecrire_csv("operations.csv", [EN_TETE, ["addition", 2, 3], ["multiplication", 4, 5],
                                  ["division", 10, 4]])
    ecrire_csv("operations_erreurs.csv", [EN_TETE, ["addition", 1, 1], ["division", 1, 0],
                                          ["racine", 9, 0], ["soustraction", 8, "x"],
                                          ["multiplication", 3, 3]])
    with open("octets_invalides.csv", "wb") as f:
        f.write(b"operation;a;b\naddition;1;\xff\xfe\n")
    for nom in ("journal.log", "journal_erreurs.log", "journal_stop.log", "journal_lecture.log"):
        open(nom, "w").close()  # repartir d'un journal vide à chaque exécution

    print("--- Cas normal")
    with BatchProcessor("operations.csv", "journal.log") as batch:
        for numero, resultat in batch.traiter():
            print(f"Ligne {numero} -> {resultat}")
    print("Fichiers fermés :", batch.ferme)
    afficher_fichier("journal.log")

    print("\n--- Erreurs sur certaines lignes, le lot continue")
    with BatchProcessor("operations_erreurs.csv", "journal_erreurs.log",
                        continuer_sur_erreur=True) as batch:
        batch.traiter()
    print(f"{batch.traitees} traitée(s), {batch.erreurs} erreur(s) | fermés : {batch.ferme}")
    afficher_fichier("journal_erreurs.log")

    print("\n--- Erreur sur une ligne, le lot s'arrête (fichiers quand même fermés)")
    try:
        with BatchProcessor("operations_erreurs.csv", "journal_stop.log") as batch:
            batch.traiter()
    except ZeroDivisionError as e:
        print("Exception propagée :", type(e).__name__, "—", e, "| fermés :", batch.ferme)
    afficher_fichier("journal_stop.log")

    print("\n--- Erreurs de lecture")
    for chemin in ("absent.csv", "octets_invalides.csv"):
        try:
            with BatchProcessor(chemin, "journal_lecture.log") as batch:
                batch.traiter()
        except LectureErreur as e:
            print(f"LectureErreur ({chemin}) : {e} | fermés : {batch.ferme}")
    afficher_fichier("journal_lecture.log")

    print("\n--- Erreur d'écriture (dossier du journal inexistant)")
    try:
        with BatchProcessor("operations.csv", "dossier_absent/journal.log") as batch:
            batch.traiter()
    except EcritureErreur as e:
        print("EcritureErreur :", e)