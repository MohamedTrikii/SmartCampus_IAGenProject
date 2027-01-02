"""Relances, rappels de rendez-vous et envoi des emails en attente, une seule fois (le planificateur le fait seul).

Usage : python -m scripts.suivi [--dry-run]
"""
import argparse

from app.db.session import SessionLocal
from app.services.follow_up import run_follow_up
from app.services.mailer import email_enabled, send_pending
from scripts import utf8_console


def main() -> None:
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="affiche le bilan sans rien enregistrer ni envoyer")
    args = parser.parse_args()
    with SessionLocal() as db:
        print(run_follow_up(db, dry_run=args.dry_run))
        if args.dry_run:
            return
        if not email_enabled():
            print("Emails désactivés (SMTP_HOST vide) : les messages sont visibles dans « Mon espace ».")
            return
        sent, failed = send_pending(db)
        print(f"Emails : {sent} envoyé(s), {failed} en échec")


if __name__ == "__main__":
    main()
