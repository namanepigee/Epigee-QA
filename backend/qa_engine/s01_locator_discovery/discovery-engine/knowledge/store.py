"""SQLite persistence for page inventory, UI states, actions and discovery events."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
import re

def now(): return datetime.now(timezone.utc).isoformat()


def _safe_json_load(value, default=None):
    """Decode JSON database fields without crashing exports on legacy/empty values."""
    if value is None:
        return default
    if isinstance(value, (dict, list, int, float, bool)):
        return value
    raw = str(value).strip()
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {"_raw_value": raw, "_parse_error": "invalid_json"}

class KnowledgeStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA synchronous=NORMAL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS pages (
          id INTEGER PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT,
          page_type TEXT DEFAULT 'unknown', first_seen TEXT NOT NULL,
          last_seen TEXT NOT NULL, status TEXT DEFAULT 'discovered', depth INTEGER
        );
        CREATE TABLE IF NOT EXISTS snapshots (
          id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL, captured_at TEXT NOT NULL,
          fingerprint TEXT NOT NULL, data TEXT NOT NULL,
          FOREIGN KEY(page_id) REFERENCES pages(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_snapshots_page ON snapshots(page_id,captured_at);
        CREATE TABLE IF NOT EXISTS page_states (
          id INTEGER PRIMARY KEY, page_id INTEGER NOT NULL, fingerprint TEXT NOT NULL,
          first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
          status TEXT DEFAULT 'discovered', element_count INTEGER DEFAULT 0,
          truncated INTEGER DEFAULT 0, UNIQUE(page_id,fingerprint),
          FOREIGN KEY(page_id) REFERENCES pages(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS elements (
          id INTEGER PRIMARY KEY, state_id INTEGER, page_id INTEGER NOT NULL,
          dom_index INTEGER NOT NULL, fingerprint TEXT NOT NULL, data TEXT NOT NULL,
          UNIQUE(state_id,fingerprint),
          FOREIGN KEY(state_id) REFERENCES page_states(id) ON DELETE CASCADE,
          FOREIGN KEY(page_id) REFERENCES pages(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_elements_page ON elements(page_id);
        CREATE TABLE IF NOT EXISTS locators (
          id INTEGER PRIMARY KEY, state_id INTEGER, page_id INTEGER NOT NULL,
          element_fingerprint TEXT NOT NULL, data TEXT NOT NULL,
          status TEXT, updated_at TEXT NOT NULL,
          FOREIGN KEY(state_id) REFERENCES page_states(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS interaction_actions (
          id INTEGER PRIMARY KEY, state_id INTEGER NOT NULL,
          element_fingerprint TEXT NOT NULL, action TEXT NOT NULL,
          status TEXT NOT NULL, result TEXT, attempted_at TEXT NOT NULL,
          UNIQUE(state_id,element_fingerprint,action),
          FOREIGN KEY(state_id) REFERENCES page_states(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS transitions (
          id INTEGER PRIMARY KEY, source_page_id INTEGER, source_state_id INTEGER,
          target_url TEXT, target_state_id INTEGER,
          action TEXT, result TEXT, created_at TEXT NOT NULL,
          FOREIGN KEY(source_page_id) REFERENCES pages(id),
          FOREIGN KEY(source_state_id) REFERENCES page_states(id),
          FOREIGN KEY(target_state_id) REFERENCES page_states(id)
        );
        CREATE TABLE IF NOT EXISTS ai_cache (
          cache_key TEXT PRIMARY KEY, response TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS ai_actions (
          id INTEGER PRIMARY KEY, page_id INTEGER, cache_key TEXT,
          action TEXT, result TEXT, created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
          id INTEGER PRIMARY KEY, event_type TEXT NOT NULL,
          payload TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_type ON events(event_type,created_at);
        ''')
        # Migrate databases created by the earlier prototype in place. SQLite
        # cannot add foreign keys to existing tables, but these columns allow
        # the new state-aware persistence methods to work without discarding data.
        migrations = {
          'pages': [('depth', 'INTEGER')],
          'elements': [('state_id', 'INTEGER')],
          'locators': [('state_id', 'INTEGER')],
          'transitions': [('source_state_id', 'INTEGER'), ('target_state_id', 'INTEGER')],
        }
        for table, columns in migrations.items():
            existing = {r['name'] for r in self.db.execute(f'PRAGMA table_info({table})')}
            for column, sql_type in columns:
                if column not in existing:
                    self.db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {sql_type}')
        self.db.commit()

    @staticmethod
    def digest(value):
        raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        return hashlib.sha256(raw.encode('utf-8')).hexdigest()

    @staticmethod
    def element_fingerprint(element):
        keys = ('tag','type','role','accessible_name','field_name','label','id','name','placeholder',
                'title','test_id','href','aria_expanded','aria_controls',
                'parent_context','parent_section','interaction_kind','component_type',
                'columns','cell_data_captured')
        payload = {k: element.get(k) for k in keys}
        # A table's identity depends on its structure and distinct action types,
        # not record counts, current page number or repeated-action frequencies.
        if element.get('component_type') == 'data_table':
            # Row-action metadata is optional and can contain None values.
            # Sorting tuples containing both None and str raises TypeError in
            # Python 3. Normalize every field to a string before deduplication
            # and sorting so incomplete DOM metadata cannot abort discovery.
            raw_actions = element.get('row_actions') or []
            normalized_actions = set()
            if isinstance(raw_actions, list):
                for action in raw_actions:
                    if not isinstance(action, dict):
                        continue
                    normalized_actions.add((
                        str(action.get('tag') or ''),
                        str(action.get('role') or ''),
                        str(action.get('name') or action.get('accessible_name') or ''),
                    ))
            payload['row_actions'] = [
                {'tag': tag, 'role': role, 'name': name}
                for tag, role, name in sorted(normalized_actions)
            ]
        return KnowledgeStore.digest(payload)

    def event(self, kind, payload):
        self.db.execute('INSERT INTO events(event_type,payload,created_at) VALUES(?,?,?)',
                        (kind, json.dumps(payload, ensure_ascii=False), now()))
        self.db.commit()

    def set_page_status(self, page_id: int, status: str) -> None:
        self.db.execute("UPDATE pages SET status=? WHERE id=?", (status, page_id))
        self.db.commit()

    def upsert_page(self, url, title='', page_type='unknown', status='discovered', depth=None):
        t = now()
        self.db.execute('''INSERT INTO pages(url,title,page_type,first_seen,last_seen,status,depth)
          VALUES(?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET
          title=excluded.title,page_type=excluded.page_type,last_seen=excluded.last_seen,
          status=excluded.status,depth=COALESCE(pages.depth,excluded.depth)''',
          (url,title,page_type,t,t,status,depth))
        self.db.commit()
        return self.db.execute('SELECT id FROM pages WHERE url=?',(url,)).fetchone()['id']

    def save_snapshot(self, page_id, data):
        fp = self.digest(data)
        self.db.execute('INSERT INTO snapshots(page_id,captured_at,fingerprint,data) VALUES(?,?,?,?)',
                        (page_id,now(),fp,json.dumps(data,ensure_ascii=False)))
        self.db.commit()
        state_fp = self.digest({
            'url': data.get('url'),
            'page_type': data.get('page_type', 'unknown'),
            'headings': data.get('headings', []),
            'dialogs': data.get('dialogs', []),
            'elements': [self.element_fingerprint(e) for e in data.get('elements', [])]
        })
        t = now()
        self.db.execute('''INSERT INTO page_states(page_id,fingerprint,first_seen,last_seen,element_count,truncated)
          VALUES(?,?,?,?,?,?) ON CONFLICT(page_id,fingerprint) DO UPDATE SET
          last_seen=excluded.last_seen,element_count=excluded.element_count,truncated=excluded.truncated''',
          (page_id,state_fp,t,t,len(data.get('elements',[])),int(bool(data.get('extraction',{}).get('truncated')))))
        state_id = self.db.execute('SELECT id FROM page_states WHERE page_id=? AND fingerprint=?',(page_id,state_fp)).fetchone()['id']
        for element in data.get('elements',[]):
            efp = self.element_fingerprint(element)
            payload = json.dumps(element,ensure_ascii=False)
            existing = self.db.execute('SELECT id FROM elements WHERE state_id=? AND fingerprint=?',
                                       (state_id,efp)).fetchone()
            if existing:
                self.db.execute('UPDATE elements SET dom_index=?,data=? WHERE id=?',
                  (element.get('index',-1),payload,existing['id']))
            else:
                self.db.execute('INSERT INTO elements(state_id,page_id,dom_index,fingerprint,data) VALUES(?,?,?,?,?)',
                  (state_id,page_id,element.get('index',-1),efp,payload))
        # element_count must describe records actually persisted for this state,
        # not the pre-deduplication DOM candidate count.
        persisted_count = self.db.execute(
            'SELECT COUNT(*) AS n FROM elements WHERE page_id=? AND state_id=?',
            (page_id, state_id)
        ).fetchone()['n']
        self.db.execute(
            'UPDATE page_states SET element_count=? WHERE id=?',
            (persisted_count, state_id)
        )
        # Remove locator rows that no longer refer to an element in their state.
        # Legacy rows without state_id cannot be reliably associated with a state.
        self.db.execute(
            """DELETE FROM locators
               WHERE page_id=? AND (
                 state_id IS NULL OR
                 NOT EXISTS (
                   SELECT 1 FROM elements e
                   WHERE e.page_id=locators.page_id
                     AND e.state_id=locators.state_id
                     AND e.fingerprint=locators.element_fingerprint
                 )
               )""",
            (page_id,)
        )
        self.db.commit()
        return fp, state_id, state_fp

    def save_locator(self, page_id, element_fp, data, status, state_id=None):
        # Guard against cross-page fingerprint collisions: when two pages share an
        # identical element fingerprint (e.g. a fully anonymous MUI DataGrid spacer
        # cell with no identifying attributes), the same fingerprint appears in both
        # pages' locator records. If the state_id passed here belongs to a snapshot
        # from a different page, skip the save — the locator would reference the wrong
        # page's snapshot and corrupt resolution queries.
        if state_id is not None:
            row = self.db.execute(
                'SELECT page_id FROM page_states WHERE id=?', (state_id,)
            ).fetchone()
            if row and row['page_id'] != page_id:
                return
        self.db.execute(
            'DELETE FROM locators WHERE page_id=? AND state_id IS ? AND element_fingerprint=?',
            (page_id, state_id, element_fp)
        )
        self.db.execute(
            'INSERT INTO locators(state_id,page_id,element_fingerprint,data,status,updated_at) '
            'VALUES(?,?,?,?,?,?)',
            (state_id, page_id, element_fp, json.dumps(data, ensure_ascii=False), status, now())
        )
        self.db.commit()

    def record_interaction(self, state_id, element_fp, action, result):
        status = result.get('status','unknown')
        self.db.execute('''INSERT INTO interaction_actions(state_id,element_fingerprint,action,status,result,attempted_at)
          VALUES(?,?,?,?,?,?) ON CONFLICT(state_id,element_fingerprint,action) DO UPDATE SET
          status=excluded.status,result=excluded.result,attempted_at=excluded.attempted_at''',
          (state_id,element_fp,action,status,json.dumps(result,ensure_ascii=False),now()))
        self.db.commit()

    def get_state_action_keys(self, state_id):
        rows = self.db.execute('SELECT element_fingerprint FROM interaction_actions WHERE state_id=?',(state_id,)).fetchall()
        return {r['element_fingerprint'] for r in rows}

    def transition(self, source, target, action, result, source_state_id=None, target_state_id=None):
        """Persist an observed edge between UI states; URL targets may be linked later."""
        if target_state_id is None and target:
            existing_target = self.db.execute(
                """SELECT ps.id FROM pages p
                   JOIN page_states ps ON ps.page_id=p.id
                   WHERE p.url=? ORDER BY ps.id LIMIT 1""",
                (target,)
            ).fetchone()
            if existing_target:
                target_state_id = existing_target["id"]
        self.db.execute(
            """INSERT INTO transitions(
                 source_page_id,source_state_id,target_url,target_state_id,action,result,created_at
               ) VALUES(?,?,?,?,?,?,?)""",
            (source, source_state_id, target, target_state_id,
             json.dumps(action, ensure_ascii=False),
             json.dumps(result, ensure_ascii=False), now())
        )
        self.db.commit()

    def link_pending_transitions(self, target_url, target_state_id):
        """Attach observed URL-navigation transitions to the captured destination state."""
        self.db.execute(
            """UPDATE transitions SET target_state_id=?
               WHERE target_state_id IS NULL AND target_url=?""",
            (target_state_id, target_url)
        )
        self.db.commit()

    def get_ai_cache(self, key):
        row = self.db.execute('SELECT response FROM ai_cache WHERE cache_key=?',(key,)).fetchone()
        return json.loads(row['response']) if row else None

    def put_ai_cache(self, key, response):
        self.db.execute('INSERT OR REPLACE INTO ai_cache(cache_key,response,created_at) VALUES(?,?,?)',
          (key,json.dumps(response,ensure_ascii=False),now()))
        self.db.commit()

    def get_ai_action_keys(self, key):
        rows = self.db.execute('SELECT action FROM ai_actions WHERE cache_key=?',(key,)).fetchall()
        return {self.digest(json.loads(r['action'])) for r in rows}

    def record_ai_action(self, page_id, key, action, result):
        self.db.execute('INSERT INTO ai_actions(page_id,cache_key,action,result,created_at) VALUES(?,?,?,?,?)',
          (page_id,key,json.dumps(action,ensure_ascii=False),json.dumps(result,ensure_ascii=False),now()))
        self.db.commit()
    
        
    def list_page_urls(self, base_url):
        """List all discovered URLs belonging to the supplied application origin."""
        base = urlparse(base_url)
        if not base.scheme or not base.netloc:
            raise ValueError("base_url must be an absolute HTTP(S) URL")
        rows = self.db.execute("SELECT url FROM pages ORDER BY url").fetchall()
        matches = []
        for row in rows:
            candidate = urlparse(row["url"])
            if (candidate.scheme.lower(), candidate.netloc.lower()) != (base.scheme.lower(), base.netloc.lower()):
                continue
            matches.append(row["url"])
        return matches

    def get_page_discovery_data(self, url):
        """
        Retrieve all discovered elements, UI states, validated locators,
        and interaction results for a page URL.
        """
        page = self.db.execute(
            "SELECT * FROM pages WHERE url = ?",
            (url,)
        ).fetchone()

        if not page:
            return None

        page = dict(page)

        states = self.db.execute(
            """
            SELECT *
            FROM page_states
            WHERE page_id = ?
            ORDER BY id
            """,
            (page["id"],)
        ).fetchall()

        exported_states = []
        # Shared element definitions keyed by fingerprint — avoids repeating the
        # full element dict for nav/header elements that appear in every state.
        element_index = {}
        # Internal fields stored for engine use but redundant in the export:
        # locator_candidates and locator_validation are duplicated inside
        # locators[0].validation; action_classification is a transient label.
        _STRIP_KEYS = {"locator_candidates", "locator_validation", "action_classification"}

        for state_row in states:
            state = dict(state_row)
            state_id = state["id"]

            element_rows = self.db.execute(
                """
                SELECT fingerprint, data
                FROM elements
                WHERE page_id = ? AND state_id = ?
                ORDER BY dom_index
                """,
                (page["id"], state_id)
            ).fetchall()

            exported_elements = []

            for element_row in element_rows:
                element_fp = element_row["fingerprint"]

                # Register the element definition once; subsequent states only
                # reference the fingerprint so identical elements are not repeated.
                if element_fp not in element_index:
                    element_data = _safe_json_load(element_row["data"], default={})
                    # Strip redundant and null fields to reduce file size.
                    clean_data = {
                        k: v for k, v in element_data.items()
                        if k not in _STRIP_KEYS and v is not None and v != "" and v != []
                    }
                    element_index[element_fp] = clean_data

                # Retrieve all locator validation records for this element.
                locator_rows = self.db.execute(
                    """
                    SELECT data, status, updated_at
                    FROM locators
                    WHERE page_id = ?
                      AND state_id = ?
                      AND element_fingerprint = ?
                    ORDER BY id
                    """,
                    (page["id"], state_id, element_fp)
                ).fetchall()

                locators = []

                for locator_row in locator_rows:
                    locator_data = _safe_json_load(locator_row["data"], default={})
                    locators.append({
                        "validation_status": locator_row["status"],
                        "updated_at": locator_row["updated_at"],
                        "validation": locator_data
                    })

                # Retrieve interaction history for this element.
                interaction_rows = self.db.execute(
                    """
                    SELECT action, status, result, attempted_at
                    FROM interaction_actions
                    WHERE state_id = ?
                      AND element_fingerprint = ?
                    ORDER BY attempted_at
                    """,
                    (state_id, element_fp)
                ).fetchall()

                interactions = []

                for interaction_row in interaction_rows:
                    raw_status = interaction_row["status"]
                    raw_result = interaction_row["result"]
                    decoded_status = _safe_json_load(raw_status, default=None)
                    decoded_result = _safe_json_load(raw_result, default=None)

                    # Compatibility with records written by the earlier prototype,
                    # which accidentally swapped the status and result SQL values.
                    if isinstance(decoded_status, dict) and (
                        decoded_result is None
                        or isinstance(decoded_result, str)
                        or (isinstance(decoded_result, dict) and "_raw_value" in decoded_result)
                    ):
                        result_value = decoded_status
                        status_value = str(
                            decoded_status.get("status")
                            or decoded_result
                            or "unknown"
                        )
                    else:
                        status_value = str(raw_status or "unknown")
                        result_value = decoded_result

                    interactions.append({
                        "action": interaction_row["action"],
                        "status": status_value,
                        "result": result_value,
                        "attempted_at": interaction_row["attempted_at"]
                    })

                exported_elements.append({
                    "element_fingerprint": element_fp,
                    "locators": locators,
                    "interactions": interactions
                })

            exported_states.append({
                "state_id": state_id,
                "state_fingerprint": state["fingerprint"],
                "first_seen": state["first_seen"],
                "last_seen": state["last_seen"],
                "status": state["status"],
                "element_count": state["element_count"],
                "truncated": bool(state["truncated"]),
                "elements": exported_elements
            })

        transition_rows = self.db.execute(
            """SELECT t.*, sp.url AS source_url
               FROM transitions t
               LEFT JOIN pages sp ON sp.id=t.source_page_id
               WHERE t.source_page_id=? OR t.target_url=?
               ORDER BY t.id""",
            (page["id"], page["url"])
        ).fetchall()
        exported_transitions = []
        for row in transition_rows:
            action_data = _safe_json_load(row["action"], default={})
            result_data = _safe_json_load(row["result"], default={})
            exported_transitions.append({
                "transition_id": row["id"],
                "source_url": row["source_url"],
                "source_state_id": row["source_state_id"],
                "target_url": row["target_url"],
                "target_state_id": row["target_state_id"],
                "trigger": action_data,
                "result": result_data,
                "execution_status": result_data.get("status", "unknown")
                    if isinstance(result_data, dict) else "unknown",
                "created_at": row["created_at"],
                "direction": "outgoing" if row["source_page_id"] == page["id"] else "incoming"
            })

        for state in exported_states:
            state_id = state["state_id"]
            state["opened_by"] = [
                edge for edge in exported_transitions
                if edge.get("target_state_id") == state_id
            ]
            state["opens"] = [
                edge for edge in exported_transitions
                if edge.get("source_state_id") == state_id
            ]

        # Build a lookup: (parent_combobox_name, parent_combobox_id) -> sorted options list.
        # Each entry: {name, locator} where locator is the best validated locator for
        # that option element across all states.
        # Options with no parent linkage (parent_combobox_name is None) are skipped.
        _cb_options: dict = {}  # (name, id) -> dict of opt_name -> {name, locator}
        for efp, edata in element_index.items():
            if (edata.get("role") or "").lower() != "option":
                continue
            cb_name = edata.get("parent_combobox_name")
            cb_id   = edata.get("parent_combobox_id")
            if not cb_name:
                continue
            key = (cb_name, cb_id)
            opt_name = edata.get("accessible_name") or ""
            opt_locator = None
            for st in exported_states:
                for sel in st.get("elements", []):
                    if sel["element_fingerprint"] == efp:
                        for loc in sel.get("locators", []):
                            if loc.get("validation_status") == "validated":
                                sel_loc = (loc.get("validation") or {}).get("selected_locator")
                                if sel_loc:
                                    opt_locator = sel_loc
                                break
                    if opt_locator:
                        break
                if opt_locator:
                    break
            entry = {"name": opt_name}
            if opt_locator:
                entry["locator"] = opt_locator
            _cb_options.setdefault(key, {})[opt_name] = entry

        def _resolve_opts(cb_name, cb_id):
            opts_dict = _cb_options.get((cb_name, cb_id)) or _cb_options.get((cb_name, None))
            if not opts_dict:
                for (kname, _kid), oval in _cb_options.items():
                    if kname == cb_name:
                        opts_dict = oval
                        break
            return sorted(opts_dict.values(), key=lambda x: x["name"]) if opts_dict else None

        # Attach options to each combobox entry in exported_states[n].elements[],
        # alongside its locators. This keeps all locator information together in the
        # state layer rather than mixing it into the element definition.
        for st in exported_states:
            for sel in st.get("elements", []):
                efp = sel["element_fingerprint"]
                edata = element_index.get(efp, {})
                if (edata.get("role") or "").lower() != "combobox":
                    continue
                cb_name = edata.get("accessible_name") or ""
                cb_id   = edata.get("id") or None
                opts = _resolve_opts(cb_name, cb_id)
                if opts:
                    sel["options"] = opts

        return {
            "schema_version": "1.4",
            "page": {
                "url": page["url"],
                "title": page["title"],
                "page_type": page["page_type"],
                "status": page["status"],
                "depth": page["depth"],
                "first_seen": page["first_seen"],
                "last_seen": page["last_seen"]
            },
            # Element definitions indexed by fingerprint. Each state's element list
            # contains only the fingerprint + per-state data (locators, interactions).
            "elements": element_index,
            "states": exported_states,
            "transitions": exported_transitions
        }


    def close(self):
        self.db.commit()
        self.db.close()
