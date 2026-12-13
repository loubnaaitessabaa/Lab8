import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path


def horodatage():
    return f"{datetime.now():%Y-%m-%d %H:%M:%S}"


# Extension : journal avec horodatage automatique
class Journal:
    """Fichier de log utilisable avec 'with' ; chaque ligne reçoit son horodatage."""

    def __init__(self, chemin):
        self.chemin = Path(chemin)
        self._f = None
        self._verrou = threading.Lock()  # plusieurs threads peuvent écrire en même temps

    def __enter__(self):
        self._f = self.chemin.open("a", encoding="utf-8")
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self._f.close()
        return False

    @property
    def ferme(self):
        return self._f is None or self._f.closed

    def ecrire(self, niveau, message):
        if self.ferme:
            raise RuntimeError("Le journal n'est pas ouvert.")
        with self._verrou:
            self._f.write(f"[{horodatage()}] [{niveau}] {message}\n")
            self._f.flush()  # la trace est sur disque même si le programme plante ensuite


# Extension : mixin de journalisation
class LogMixin:
    """Écrit dans self.journal s'il existe, sinon dans la console."""

    journal = None

    def log(self, niveau, message):
        if self.journal is not None:
            self.journal.ecrire(niveau, message)
        else:
            print(f"[{horodatage()}] [{niveau}] {message}")


# Partie 1
class ConnectionManager(LogMixin):
    def __init__(self, service_name, journal=None, echec_connexion=False):
        self.service_name = service_name
        self.journal = journal
        self.echec_connexion = echec_connexion
        self.connecte = False

    def __enter__(self):
        if self.echec_connexion:  # si __enter__ échoue, __exit__ n'est PAS appelé
            self.log("ERREUR", f"Connexion à {self.service_name} impossible.")
            raise ConnectionError(f"{self.service_name} injoignable")
        self.connecte = True
        self.log("INFO", f"Connexion à {self.service_name} établie.")
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.connecte = False
        self.log("INFO", f"Déconnexion de {self.service_name}.")
        if exc_type:
            self.log("ERREUR", f"Erreur détectée : {exc_type.__name__} — {exc_value}")
        return False  # l'exception continue de se propager


# Extension : plusieurs connexions en séquence
@contextmanager
def ouvrir_connexions(services, journal=None):
    with ExitStack() as stack:
        yield [stack.enter_context(ConnectionManager(s, journal)) for s in services]


# Extension : plusieurs connexions en parallèle
def tache(service, journal, echec=False):
    with ConnectionManager(service, journal) as conn:
        time.sleep(0.05)  # simule un traitement
        if echec:
            raise RuntimeError(f"Erreur de traitement sur {conn.service_name}")
        return "OK"


def executer_en_parallele(services, journal, service_en_echec=None):
    resultats = {}
    with ThreadPoolExecutor(max_workers=len(services)) as pool:
        futures = {s: pool.submit(tache, s, journal, s == service_en_echec) for s in services}
        for service, futur in futures.items():
            try:
                resultats[service] = futur.result()
            except RuntimeError as e:
                resultats[service] = f"échec ({e})"
    return resultats


def afficher_fichier(chemin):
    print(Path(chemin).read_text(encoding="utf-8"), end="")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as dossier:
        chemin_log = Path(dossier) / "log.txt"

        print("--- Partie 1 : ConnectionManager seul")
        with ConnectionManager("Serveur X") as conn:
            print("Travail en cours sur", conn.service_name)
        try:
            with ConnectionManager("Serveur X"):
                raise ValueError("donnée invalide")
        except ValueError:
            print("(l'exception a bien été propagée)")

        print("\n--- Partie 2 : ExitStack, fichier de log + connexion")
        with ExitStack() as stack:
            log = stack.enter_context(open(chemin_log, "a", encoding="utf-8"))
            conn = stack.enter_context(ConnectionManager("Serveur X"))
            log.write(f"[{horodatage()}] Tâche effectuée sur {conn.service_name}\n")
        afficher_fichier(chemin_log)
        print("Log fermé :", log.closed, "| connexion fermée :", not conn.connecte)

        print("\n--- Partie 3 : erreur dans le bloc")
        try:
            with ExitStack() as stack:
                log = stack.enter_context(open(chemin_log, "a", encoding="utf-8"))
                conn = stack.enter_context(ConnectionManager("Base Y"))
                raise RuntimeError("Erreur de traitement")
        except RuntimeError as e:
            print("Exception reçue :", e)
        print("Log fermé :", log.closed, "| connexion fermée :", not conn.connecte)

        print("\n--- Extension : Journal + mixin (tout dans le fichier)")
        chemin_journal = Path(dossier) / "journal.txt"
        with Journal(chemin_journal) as journal:
            with ConnectionManager("Base Y", journal) as conn:
                journal.ecrire("INFO", "Requête exécutée")
            try:
                with ConnectionManager("Base Y", journal):
                    raise RuntimeError("Erreur de traitement")
            except RuntimeError:
                pass
        afficher_fichier(chemin_journal)
        print("Journal fermé :", journal.ferme)

        print("\n--- Extension : plusieurs connexions, la 3e échoue")
        try:
            with ExitStack() as stack:
                for nom, echec in (("S1", False), ("S2", False), ("S3", True)):
                    stack.enter_context(ConnectionManager(nom, echec_connexion=echec))
        except ConnectionError as e:
            print("ConnectionError :", e)

        print("\n--- Extension : connexions en parallèle")
        chemin_parallele = Path(dossier) / "parallele.txt"
        services = ["Service 1", "Service 2", "Service 3"]
        with Journal(chemin_parallele) as journal:
            resultats = executer_en_parallele(services, journal, service_en_echec="Service 2")
        for service, resultat in resultats.items():
            print(f"{service} -> {resultat}")
        lignes = chemin_parallele.read_text(encoding="utf-8").splitlines()
        for service in services:
            connecte = any(f"Connexion à {service} établie" in l for l in lignes)
            deconnecte = any(f"Déconnexion de {service}" in l for l in lignes)
            print(f"{service} : connexion={connecte}, déconnexion={deconnecte}")