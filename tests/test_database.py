from __future__ import annotations

import sqlite3

from database import Database

from .conftest import GUILD_ID, PA


def test_add_player_et_doublon(db: Database) -> None:
    assert db.add_player("Alice", "EUW", PA, GUILD_ID) is True
    assert db.add_player("Alice", "EUW", PA, GUILD_ID) is False
    # Même joueur sur un autre serveur : autorisé.
    assert db.add_player("Alice", "EUW", PA, GUILD_ID + 1) is True
    assert len(db.get_all_players()) == 2


def test_remove_player_insensible_a_la_casse(db: Database) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    assert db.remove_player("alice", "euw", GUILD_ID) is True
    assert db.remove_player("Alice", "EUW", GUILD_ID) is False
    assert db.list_players(GUILD_ID) == []


def test_rename_player_sur_tous_les_serveurs(db: Database) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.add_player("Alice", "EUW", PA, GUILD_ID + 1)

    assert db.rename_player(PA, "Alicia", "FR1") == 2
    assert db.rename_player(PA, "Alicia", "FR1") == 0  # rien n'a changé
    assert {(p.riot_id, p.tag) for p in db.get_all_players()} == {("Alicia", "FR1")}
    assert db.find_player("Alicia", "FR1", GUILD_ID) is not None
    assert db.find_player("Alice", "EUW", GUILD_ID) is None


def test_mises_a_jour_joueur(db: Database) -> None:
    db.add_player("Alice", "EUW", PA, GUILD_ID)
    db.update_last_match_id(PA, GUILD_ID, "EUW1_1")
    db.update_streak(PA, GUILD_ID, -3)
    db.update_rank(PA, GUILD_ID, "GOLD", "II")

    (player,) = db.list_players(GUILD_ID)
    assert player.last_match_id == "EUW1_1"
    assert player.streak == -3
    assert (player.solo_tier, player.solo_rank) == ("GOLD", "II")


def test_salon_d_alerte_upsert(db: Database) -> None:
    assert db.get_channel(GUILD_ID) is None
    db.set_channel(GUILD_ID, 10)
    db.set_channel(GUILD_ID, 11)
    assert db.get_channel(GUILD_ID) == 11


def test_migration_ancienne_base(tmp_path) -> None:
    """Une base créée sans les colonnes streak/solo_* est migrée à l'ouverture."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE tracked_players (riot_id TEXT NOT NULL, tag TEXT NOT NULL, puuid TEXT NOT NULL,"
        " guild_id INTEGER NOT NULL, last_match_id TEXT, PRIMARY KEY (puuid, guild_id))"
    )
    conn.execute("INSERT INTO tracked_players VALUES ('Alice', 'EUW', ?, ?, 'EUW1_1')", (PA, GUILD_ID))
    conn.commit()
    conn.close()

    database = Database(path)
    (player,) = database.list_players(GUILD_ID)
    assert player.last_match_id == "EUW1_1"
    assert player.streak == 0
    assert player.solo_tier is None
    assert database.schema_version == 15
    database.close()


def test_migration_base_partiellement_migree(tmp_path) -> None:
    """Ancienne base qui avait déjà streak mais pas solo_tier/solo_rank."""
    path = tmp_path / "partial.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE tracked_players (riot_id TEXT NOT NULL, tag TEXT NOT NULL, puuid TEXT NOT NULL,"
        " guild_id INTEGER NOT NULL, last_match_id TEXT, streak INTEGER DEFAULT 0,"
        " PRIMARY KEY (puuid, guild_id))"
    )
    conn.execute("INSERT INTO tracked_players VALUES ('Alice', 'EUW', ?, ?, NULL, 4)", (PA, GUILD_ID))
    conn.commit()
    conn.close()

    database = Database(path)
    (player,) = database.list_players(GUILD_ID)
    assert player.streak == 4
    database.update_rank(PA, GUILD_ID, "GOLD", "I")
    database.close()


def test_reouverture_ne_rejoue_pas_les_migrations(tmp_path) -> None:
    path = tmp_path / "db.db"
    Database(path).close()
    database = Database(path)
    assert database.schema_version == 15
    database.close()


def test_cree_le_dossier_parent(tmp_path) -> None:
    database = Database(tmp_path / "sous" / "dossier" / "botdiff.db")
    assert (tmp_path / "sous" / "dossier" / "botdiff.db").exists()
    database.close()


def test_base_de_prod_en_version_7_recoit_les_stats_des_awards(tmp_path) -> None:
    """La prod est en version 7 (objectifs) : la migration 8 ajoute les stats sans toucher aux objectifs."""
    from database import MIGRATIONS

    path = tmp_path / "prod.db"
    conn = sqlite3.connect(path)
    for migration in MIGRATIONS[:7]:
        migration(conn)
    conn.execute("PRAGMA user_version = 7")
    conn.execute(
        "INSERT INTO goals (puuid, guild_id, target_tier, target_division, created_at, last_played_at)"
        " VALUES ('p', 1, 'GOLD', 'IV', 0, 0)"
    )
    conn.commit()
    conn.close()

    database = Database(path)
    assert database.schema_version == 15
    columns = {row[1] for row in database.conn.execute("PRAGMA table_info(match_results)")}
    assert {"kills", "deaths", "assists", "vision", "champion", "team_id", "lp_delta"} <= columns
    assert database.conn.execute("SELECT target_tier FROM goals").fetchone()[0] == "GOLD"
    database.close()


def test_mode_wal_et_sauvegarde(tmp_path) -> None:
    """WAL activé ; la sauvegarde inclut les écritures encore dans le fichier -wal."""
    from datetime import datetime

    from cogs.backup import make_backup

    path = tmp_path / "wal.db"
    database = Database(path)
    assert database.conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert database.conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
    database.add_player("Alice", "EUW", "puuid-wal", 1)
    assert (tmp_path / "wal.db-wal").exists()  # écriture pas encore reportée dans le fichier principal
    backup = make_backup(database, datetime(2026, 12, 3, 12, 0))
    assert backup.players == 1
    # la sauvegarde reste un fichier SQLite classique, restaurable en mémoire
    import gzip
    import sqlite3

    restored = sqlite3.connect(":memory:")
    restored.deserialize(gzip.decompress(backup.data))
    assert restored.execute("SELECT riot_id FROM tracked_players").fetchone()[0] == "Alice"
    restored.close()
    database.close()
    reopened = Database(path)
    assert reopened.find_player("Alice", "EUW", 1) is not None
    reopened.close()


def test_migration_garde_les_serveurs_configures_en_francais(tmp_path) -> None:
    from database import MIGRATIONS

    path = tmp_path / "prod.db"
    conn = sqlite3.connect(path)
    for migration in MIGRATIONS[:12]:
        migration(conn)
    conn.execute("PRAGMA user_version = 12")
    conn.executemany("INSERT INTO config (guild_id, channel_id) VALUES (?, 10)", [(1,), (2,)])
    conn.execute("INSERT INTO guild_settings (guild_id, language) VALUES (2, 'en')")
    conn.commit()
    conn.close()

    database = Database(path)
    assert database.saved_language(1) == "fr"  # configuré, sans langue choisie
    assert database.saved_language(2) == "en"  # choix conservé
    assert database.saved_language(3) is None  # nouveau serveur
    database.close()
