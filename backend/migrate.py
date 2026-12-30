"""Brings the database up to date with supabase/migrations/*.sql.  python backend/migrate.py [--check]

Every file runs once, in order, as one unit: if it fails, nothing of it stays and nothing after it runs. What has run is
kept in the database itself (private.migrations), so everyone in the team can start the app without running it twice.
Needs DATABASE_URL in backend/.env (see .env.example). Never change a file that has run; add a new one.
"""
import hashlib
import os
import pathlib
import re
import sys

HERE = pathlib.Path(__file__).resolve().parent
FOLDER = HERE.parent / "supabase" / "migrations"
# These two could have been pasted into Supabase by hand before this script existed: how to recognise that.
BY_HAND = {
    "0001_accounts_and_projects.sql": "select to_regclass('public.profiles') is not null",
    "0002_one_plan_per_project.sql": "select exists (select 1 from information_schema.columns where table_schema = 'public' and table_name = 'projects' and column_name = 'freed_at')",
}


class Problem(Exception):
    """Something the person starting the app can fix; shown without a traceback."""


def setting(name):
    if os.environ.get(name):
        return os.environ[name]
    file = HERE / ".env"
    for line in file.read_text(encoding="utf-8").splitlines() if file.exists() else []:
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip("'\"")
    return ""


def body(text):
    """The file without its own begin/commit: the whole file and its record are committed together here."""
    return re.sub(r"(?mi)^(begin|commit);[ \t]*$", "", text)


def fingerprint(text):
    return hashlib.sha256(text.replace("\r\n", "\n").encode()).hexdigest()      # the same on Windows and Mac


def migrate(url, folder=FOLDER, check=False, say=print):
    try:
        import psycopg
    except ImportError:
        raise Problem("A package is missing. Run: pip install -r backend/requirements.txt")
    if "[YOUR-PASSWORD]" in url:
        raise Problem("DATABASE_URL in backend/.env still says [YOUR-PASSWORD]. Put the database password there.")
    try:
        db = psycopg.connect(url, autocommit=True, connect_timeout=15, prepare_threshold=None)
    except (psycopg.OperationalError, psycopg.ProgrammingError) as e:
        why = str(e).lower()
        if "password" in why or "authentication" in why:
            raise Problem("Supabase refused the password in DATABASE_URL (backend/.env). Special characters in it must be written as %-codes, for example @ as %40.") from None
        raise Problem("Could not reach the database. Check your internet, that the Supabase project is not paused, and that DATABASE_URL is the 'Session pooler' address.") from None
    done = []
    with db:
        db.execute("create schema if not exists private")
        db.execute("revoke all on schema private from public")
        db.execute("create table if not exists private.migrations (name text primary key, fingerprint text not null, run_at timestamptz not null default now())")
        files = sorted(folder.glob("*.sql"))
        if not files:
            raise Problem(f"No files found in {folder}")
        for file in files:
            text = file.read_text(encoding="utf-8")
            with db.transaction():
                # One starter at a time: a teammate starting at the same moment waits here, then sees the work is done.
                db.execute("lock table private.migrations in exclusive mode")
                row = db.execute("select fingerprint from private.migrations where name = %s", [file.name]).fetchone()
                if row:
                    if row[0] != fingerprint(text):
                        raise Problem(f"{file.name} was changed after it ran on this database. Undo that change and put the new work in a new file.")
                    continue
                if check:
                    done.append(file.name)
                    continue
                if not (file.name in BY_HAND and db.execute(BY_HAND[file.name]).fetchone()[0]):
                    try:
                        db.execute(body(text))
                    except psycopg.Error as e:
                        raise Problem(f"{file.name} failed, and nothing of it was kept.\n  {e.diag.message_primary or e}") from None
                    done.append(file.name)
                db.execute("insert into private.migrations (name, fingerprint) values (%s, %s)", [file.name, fingerprint(text)])
    db.close()
    say(("Waiting to run: " if check else "Database updated: ") + ", ".join(done) if done else "Database is up to date.")
    return done


if __name__ == "__main__":
    address = setting("DATABASE_URL")
    try:
        if not address:
            raise Problem("DATABASE_URL is not set in backend/.env. See backend/.env.example.")
        migrate(address, check="--check" in sys.argv)
    except Problem as e:
        sys.exit(f"Database not updated. {e}")
