import logging
import os
import sqlite3
import sys
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path

logger = logging.getLogger("contexte")


# Partie 1 : classe avec __enter__ / __exit__
class TempFileWriter:
    """Écrit dans un fichier temporaire, supprimé à la sortie du bloc with."""

    def __enter__(self):
        # mkstemp crée un nom unique : on n'écrase jamais un fichier existant (contrairement à "temp.txt")
        descripteur, nom = tempfile.mkstemp(suffix=".txt")
        os.close(descripteur)
        self.filepath = Path(nom)
        self.f = self.filepath.open("w", encoding="utf-8")
        logger.info("Ouverture de %s", self.filepath.name)
        return self.f

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            self.f.close()
        finally:  # le fichier est supprimé même si close() échoue
            self.filepath.unlink(missing_ok=True)
            logger.info("Fermeture et suppression de %s", self.filepath.name)
        return False  # ne masque jamais l'exception éventuelle


# Partie 2 : version avec @contextmanager
@contextmanager
def temp_file():
    descripteur, nom = tempfile.mkstemp(suffix=".txt")
    os.close(descripteur)
    path = Path(nom)
    f = path.open("w", encoding="utf-8")
    logger.info("Ouverture de %s", path.name)
    try:
        yield f
    finally:
        f.close()
        path.unlink(missing_ok=True)
        logger.info("Fermeture et suppression de %s", path.name)


# Partie 3 : plusieurs ressources avec ExitStack
@contextmanager
def ouvrir_plusieurs(chemins, mode="w"):
    """Ouvre tous les fichiers ; si l'un échoue, ceux déjà ouverts sont refermés."""
    with ExitStack() as stack:
        yield [stack.enter_context(open(p, mode, encoding="utf-8")) for p in chemins]


class Ressource:
    """Ressource factice pour visualiser l'ordre d'ouverture et de fermeture."""

    def __init__(self, nom, echec=False):
        self.nom = nom
        self.echec = echec

    def __enter__(self):
        if self.echec:
            raise RuntimeError(f"Impossible d'ouvrir {self.nom}")
        logger.info("Ouverture de %s", self.nom)
        return self

    def __exit__(self, *exc):
        logger.info("Fermeture de %s", self.nom)
        return False


# Extension 1 : connexion à une base de données (transaction + fermeture garanties)
@contextmanager
def connexion_bdd(chemin=":memory:"):
    conn = sqlite3.connect(chemin)
    try:
        yield conn
        conn.commit()  # succès : on valide
    except Exception:
        conn.rollback()  # erreur : on annule
        logger.warning("Rollback de la transaction")
        raise
    finally:
        conn.close()  # 'with sqlite3.connect()' seul ne ferme PAS la connexion


# Extension 2 : verrou avec délai d'attente
@contextmanager
def verrou_avec_timeout(verrou, timeout):
    if not verrou.acquire(timeout=timeout):
        raise TimeoutError(f"Verrou non obtenu après {timeout} s")
    try:
        yield
    finally:
        verrou.release()


# Extension 3 : reprise sur exception
class Capturer:
    """Absorbe les exceptions indiquées et les garde dans .erreur (comme contextlib.suppress)."""

    def __init__(self, *exceptions):
        self.exceptions = exceptions or (Exception,)
        self.erreur = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is not None and issubclass(exc_type, self.exceptions):
            self.erreur = exc_val
            logger.warning("Exception absorbée : %s: %s", exc_type.__name__, exc_val)
            return True  # True = l'exception est supprimée, le programme continue
        return False


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(message)s", stream=sys.stdout)

    print("--- Partie 1 : __enter__ / __exit__")
    with TempFileWriter() as f:
        f.write("Contenu temporaire\n")
        f.flush()
        chemin = Path(f.name)
        print("Existe dans le bloc :", chemin.exists())
    print("Existe après le bloc :", chemin.exists())

    try:
        with TempFileWriter() as f:
            chemin = Path(f.name)
            raise ValueError("erreur dans le bloc")
    except ValueError as e:
        print("Exception propagée :", e, "| fichier supprimé :", not chemin.exists())

    print("\n--- Partie 2 : @contextmanager")
    with temp_file() as f:
        f.write("Autre test\n")
        chemin = Path(f.name)
    print("Existe après le bloc :", chemin.exists())

    print("\n--- Partie 3 : ExitStack")
    with tempfile.TemporaryDirectory() as dossier:
        chemins = [Path(dossier) / nom for nom in ("a.txt", "b.txt", "c.txt")]
        try:
            with ouvrir_plusieurs(chemins) as fichiers:
                for fichier in fichiers:
                    fichier.write("test\n")
                raise RuntimeError("erreur après l'ouverture")
        except RuntimeError:
            print("Tous fermés malgré l'erreur :", all(fichier.closed for fichier in fichiers))

    try:
        with ExitStack() as stack:
            for res in (Ressource("A"), Ressource("B"), Ressource("C", echec=True)):
                stack.enter_context(res)
    except RuntimeError as e:
        print("Erreur :", e, "(A et B ont été refermés, dans l'ordre inverse)")

    print("\n--- Extension : base de données")
    with tempfile.TemporaryDirectory() as dossier:
        base = str(Path(dossier) / "test.db")
        with connexion_bdd(base) as conn:
            conn.execute("CREATE TABLE articles (nom TEXT)")
            conn.execute("INSERT INTO articles VALUES ('Stylo')")
        try:
            with connexion_bdd(base) as conn:
                conn.execute("INSERT INTO articles VALUES ('Cahier')")
                raise RuntimeError("panne en pleine transaction")
        except RuntimeError:
            pass
        with connexion_bdd(base) as conn:
            lignes = conn.execute("SELECT nom FROM articles").fetchall()
        print("Lignes en base après le rollback :", lignes)

    print("\n--- Extension : verrou")
    verrou = threading.Lock()
    with verrou_avec_timeout(verrou, 1):
        print("Verrou obtenu, occupé :", verrou.locked())
    print("Après le bloc, occupé :", verrou.locked())
    verrou.acquire()  # on le garde, donc la prochaine demande va expirer
    try:
        with verrou_avec_timeout(verrou, 0.1):
            pass
    except TimeoutError as e:
        print("TimeoutError :", e)
    verrou.release()

    print("\n--- Extension : reprise sur exception")
    with Capturer(ZeroDivisionError) as c:
        1 / 0
    print("Le programme continue ; erreur capturée :", repr(c.erreur))

    try:
        with Capturer(ZeroDivisionError):
            int("abc")  # ValueError : pas dans la liste, donc propagée
    except ValueError:
        print("ValueError non absorbée, donc propagée")

    essais = {"n": 0}
    for tentative in range(1, 4):  # pour réessayer, on utilise une boucle autour du with
        with Capturer(ConnectionError) as c:
            essais["n"] += 1
            if essais["n"] < 3:
                raise ConnectionError("réseau indisponible")
        if c.erreur is None:
            print(f"Réussi à la tentative {tentative}")
            break