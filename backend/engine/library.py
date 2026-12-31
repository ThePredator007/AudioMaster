"""Fast SQLite-backed Local Game SFX Library Indexer & Search Engine."""

from __future__ import annotations

import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any

import soundfile as sf

AUDIO_EXTENSIONS = {".wav", ".ogg", ".mp3", ".flac", ".aif", ".aiff"}
# The library is named in English; these let Turkish words find it
TURKISH_TERMS = {
    "adım": "footstep", "ayak": "footstep", "yürüme": "walk", "yürüyüş": "walk", "koşma": "run", "koşu": "run",
    "çim": "grass", "çimen": "grass", "çimende": "grass", "toprak": "dirt", "kar": "snow", "karda": "snow", "su": "water",
    "beton": "concrete", "ahşap": "wood", "tahta": "wood", "çakıl": "gravel", "cam": "glass", "taş": "stone", "metal": "metal",
    "silah": "firearm", "tabanca": "pistol", "tüfek": "rifle", "şarjör": "magazine", "mermi": "bullet", "ateş": "fire",
    "kılıç": "sword", "yumruk": "punch", "darbe": "impact", "vuruş": "hit", "patlama": "explosion", "büyü": "magic",
    "düğme": "button", "buton": "button", "tıklama": "click", "tık": "click", "arayüz": "ui", "menü": "ui", "para": "coin",
    "altın": "gold", "kapı": "door", "rüzgar": "wind", "yağmur": "rain", "gök": "thunder", "canavar": "monster",
    "çığlık": "scream", "araba": "car", "motor": "engine", "uzay": "space", "robot": "robot", "hayvan": "animal",
}
# Tried only when the words themselves find nothing
SYNONYMS = {
    "gun": ("firearm", "pistol", "rifle"), "mag": ("magazine",), "clip": ("magazine",), "step": ("footstep",),
    "blade": ("sword",), "blast": ("explosion",), "forest": ("woods", "nature"), "lawn": ("grass",), "money": ("coin", "coins"),
    "pickup": ("collect", "coin"), "hover": ("tap", "tick"), "menu": ("ui", "button"), "shot": ("gunshot", "fire"),
    "cloth": ("clothes", "fabric"), "monster": ("creature",), "creature": ("monster",), "spell": ("magic",),
    "hit": ("impact",), "impact": ("hit",), "swing": ("whoosh", "swoosh"), "whoosh": ("swoosh", "swing"),
}
RR_PATTERN = re.compile(r"(?:_|-)rr(\d+)", re.IGNORECASE)
# Folders registered on first run: set AUDIOMASTER_SFX_DIRS to one or more paths
DEFAULT_DISCOVERY_DIRS = [
    Path(p) for p in os.environ.get("AUDIOMASTER_SFX_DIRS", "").split(os.pathsep) if p
]


class SFXLibraryIndex:
    """Indexes local SFX folders (10,000+ samples) with millisecond search and header metadata."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_db()
        self._auto_register_defaults()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS library_roots (
                    path TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS samples (
                    path TEXT PRIMARY KEY,
                    root_path TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    category TEXT NOT NULL,
                    subcategory TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    is_loop INTEGER NOT NULL DEFAULT 0,
                    rr_group TEXT NOT NULL DEFAULT '',
                    rr_index INTEGER NOT NULL DEFAULT 0,
                    duration_ms REAL,
                    sample_rate INTEGER,
                    channels INTEGER,
                    file_size INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_samples_cat ON samples(category);
                CREATE INDEX IF NOT EXISTS idx_samples_loop ON samples(is_loop);
                CREATE INDEX IF NOT EXISTS idx_samples_rr ON samples(rr_group);
                """
            )

    def _auto_register_defaults(self) -> None:
        extra = os.environ.get("AUDIOMASTER_LIBRARY_DIRS", "")
        candidates = list(DEFAULT_DISCOVERY_DIRS)
        if extra:
            for item in extra.split(os.pathsep):
                if item.strip():
                    candidates.append(Path(item.strip()))
        for p in candidates:
            if p.exists() and p.is_dir():
                self.add_root(p, scan=False)

    def add_root(self, folder: str | Path, label: str | None = None, scan: bool = True) -> dict[str, Any]:
        p = Path(folder).resolve()
        if not p.exists() or not p.is_dir():
            raise FileNotFoundError(f"Library folder not found: {p}")
        lbl = label or p.name
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO library_roots (path, label) VALUES (?, ?)",
                (str(p), lbl),
            )
        if scan:
            return self.scan_roots(target_root=str(p))
        return {"root": str(p), "label": lbl}

    def list_roots(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.path, r.label, COUNT(s.path) AS sample_count
                FROM library_roots r
                LEFT JOIN samples s ON s.root_path = r.path
                GROUP BY r.path, r.label
                ORDER BY r.label
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def scan_roots(self, target_root: str | None = None, read_headers: bool = True) -> dict[str, Any]:
        """Scan registered roots and populate SQLite index (reads fast WAV headers without decoding audio)."""
        roots = self.list_roots()
        if target_root:
            norm = str(Path(target_root).resolve())
            roots = [r for r in roots if r["path"] == norm]

        indexed = 0
        for r in roots:
            root_path = Path(r["path"])
            if not root_path.exists():
                continue
            batch: list[tuple[Any, ...]] = []
            for dirpath, _, filenames in os.walk(root_path):
                dp = Path(dirpath)
                rel_parts = dp.relative_to(root_path).parts
                category = rel_parts[0] if len(rel_parts) >= 1 else root_path.name
                subcategory = "/".join(rel_parts[1:]) if len(rel_parts) >= 2 else ""

                for fn in filenames:
                    ext = os.path.splitext(fn)[1].lower()
                    if ext not in AUDIO_EXTENSIONS:
                        continue
                    full = dp / fn
                    stem = os.path.splitext(fn)[0]
                    low_name = stem.lower()
                    is_loop = 1 if ("loop" in low_name or "ambience" in category.lower()) else 0

                    rr_match = RR_PATTERN.search(stem)
                    rr_idx = int(rr_match.group(1)) if rr_match else 0
                    rr_group = RR_PATTERN.sub("", stem).strip("_- ") if rr_match else ""

                    # Build clean searchable tags from category, subcategory, and filename tokens
                    tokens = re.split(r"[^a-zA-Z0-9]+", f"{category} {subcategory} {stem}".lower())
                    tags = " ".join(sorted({t for t in tokens if len(t) >= 2}))

                    dur_ms: float | None = None
                    sr: int | None = None
                    ch: int | None = None
                    if read_headers and ext in (".wav", ".flac", ".ogg", ".aif", ".aiff"):
                        try:
                            info = sf.info(str(full))
                            sr = int(info.samplerate)
                            ch = int(info.channels)
                            dur_ms = round((info.frames / max(1, info.samplerate)) * 1000.0, 2)
                        except Exception:
                            pass
                    try:
                        fsize = full.stat().st_size
                    except Exception:
                        fsize = 0

                    batch.append(
                        (
                            str(full),
                            str(root_path),
                            fn,
                            category,
                            subcategory,
                            tags,
                            is_loop,
                            rr_group,
                            rr_idx,
                            dur_ms,
                            sr,
                            ch,
                            fsize,
                        )
                    )
                    indexed += 1

            with self._lock, self._connect() as conn:
                conn.execute("DELETE FROM samples WHERE root_path = ?", (str(root_path),))
                conn.executemany(
                    """
                    INSERT OR REPLACE INTO samples
                    (path, root_path, filename, category, subcategory, tags, is_loop, rr_group, rr_index,
                     duration_ms, sample_rate, channels, file_size)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    batch,
                )

        return {"indexed_samples": indexed, "roots": self.list_roots()}

    def ensure_indexed(self) -> None:
        with self._lock, self._connect() as conn:
            cnt = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
            roots_cnt = conn.execute("SELECT COUNT(*) FROM library_roots").fetchone()[0]
        if cnt == 0 and roots_cnt > 0:
            self.scan_roots(read_headers=True)

    def get_categories(self) -> list[dict[str, Any]]:
        self.ensure_indexed()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT category, COUNT(*) AS count, SUM(is_loop) AS loops
                FROM samples
                GROUP BY category
                ORDER BY count DESC, category ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def search(
        self,
        query: str = "",
        category: str | None = None,
        is_loop: bool | None = None,
        channels: int | None = None,
        min_duration_ms: float | None = None,
        max_duration_ms: float | None = None,
        limit: int = 30,
        offset: int = 0,
        group_takes: bool = False,
    ) -> dict[str, Any]:
        """Search every word; if that finds nothing, try synonyms, then any of the words.

        group_takes lists each round-robin family once, with the number of recordings in `takes`.
        """
        self.ensure_indexed()
        # Words only: a lone "&" or "-" in "sword & shield" is not something to match
        terms = [t.lower() for t in query.split() if any(c.isalnum() for c in t)]
        terms = [TURKISH_TERMS.get(t, t) for t in terms]
        filters = (category, is_loop, channels, min_duration_ms, max_duration_ms, limit, offset, group_takes)
        attempts = [("all", False, False)]
        if any(t in SYNONYMS for t in terms):
            attempts.append(("synonyms", True, False))
        if len(terms) > 1:
            attempts.append(("any", True, True))
        for match, synonyms, any_term in attempts:
            res = self._query(terms, synonyms, any_term, *filters)
            if res["total"]:
                break
        return {"match": match, **res}

    def _query(
        self,
        terms: list[str],
        synonyms: bool,
        any_term: bool,
        category: str | None,
        is_loop: bool | None,
        channels: int | None,
        min_duration_ms: float | None,
        max_duration_ms: float | None,
        limit: int,
        offset: int,
        group_takes: bool,
    ) -> dict[str, Any]:
        clauses: list[str] = []
        params: list[Any] = []
        word_sql: list[str] = []
        for t in terms:
            like = f"%{t}%"
            one = "LOWER(filename) LIKE ? OR LOWER(category) LIKE ? OR LOWER(subcategory) LIKE ? OR tags LIKE ?"
            params.extend([like, like, like, like])
            for alt in SYNONYMS.get(t, ()) if synonyms else ():
                one += " OR (' ' || tags || ' ') LIKE ?"
                params.append(f"% {alt} %")
            word_sql.append(f"({one})")
        if word_sql:
            clauses.append(f"({(' OR ' if any_term else ' AND ').join(word_sql)})")

        if category:
            clauses.append("LOWER(category) = LOWER(?)")
            params.append(category)
        if is_loop is not None:
            clauses.append("is_loop = ?")
            params.append(1 if is_loop else 0)
        if channels is not None:
            clauses.append("channels = ?")
            params.append(int(channels))
        if min_duration_ms is not None:
            clauses.append("duration_ms >= ?")
            params.append(float(min_duration_ms))
        if max_duration_ms is not None:
            clauses.append("duration_ms <= ?")
            params.append(float(max_duration_ms))

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit = max(1, min(200, int(limit)))
        offset = max(0, int(offset))

        # Relevance ranking when query is present: exact tag token & word-boundary matches rank above substring matches (e.g. 'sword' > 'password')
        order_params: list[Any] = []
        if terms:
            first_term = terms[0]
            order_sql = f"""
                ORDER BY
                    {f"({' + '.join(word_sql)}) DESC," if any_term else ""}
                    CASE
                        WHEN LOWER(filename) LIKE ? THEN 0
                        WHEN (' ' || tags || ' ') LIKE ? THEN 1
                        WHEN LOWER(category) LIKE ? THEN 2
                        ELSE 3
                    END ASC,
                    category ASC,
                    filename ASC
            """
            order_params = [*(params[: sum(s.count("?") for s in word_sql)] if any_term else []), f"{first_term}%", f"% {first_term} %", f"%{first_term}%"]
        else:
            order_sql = "ORDER BY category ASC, filename ASC"

        with self._lock, self._connect() as conn:
            family = "CASE WHEN rr_group = '' THEN path ELSE category || '|' || subcategory || '|' || rr_group END"
            source = f"SELECT *, COUNT(*) OVER (PARTITION BY {family}) AS takes, "
            source += f"ROW_NUMBER() OVER (PARTITION BY {family} ORDER BY rr_index, filename) AS nth FROM samples {where_sql}"
            pick = "WHERE nth = 1" if group_takes else ""
            total = conn.execute(f"SELECT COUNT(*) FROM ({source}) {pick}", params).fetchone()[0]
            rows = conn.execute(
                f"""
                SELECT path, filename, category, subcategory, is_loop, rr_group, rr_index,
                       duration_ms, sample_rate, channels, file_size, takes
                FROM ({source})
                {pick}
                {order_sql}
                LIMIT ? OFFSET ?
                """,
                [*params, *order_params, limit, offset],
            ).fetchall()
            items = []
            for r in rows:
                d = dict(r)
                d["is_loop"] = bool(d["is_loop"])
                items.append(d)

        return {"total": total, "count": len(items), "items": items}

    def find_round_robin_siblings(self, sample_path: str) -> list[dict[str, Any]]:
        """Return all round-robin variations (RR1..RRN) belonging to the same sound family."""
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT rr_group, category, subcategory FROM samples WHERE path = ?",
                (str(Path(sample_path).resolve()),),
            ).fetchone()
            if not row or not row["rr_group"]:
                return []
            siblings = conn.execute(
                """
                SELECT path, filename, rr_index, duration_ms, sample_rate, channels
                FROM samples
                WHERE rr_group = ? AND category = ? AND subcategory = ?
                ORDER BY rr_index ASC, filename ASC
                """,
                (row["rr_group"], row["category"], row["subcategory"]),
            ).fetchall()
            return [dict(s) for s in siblings]
