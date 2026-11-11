"""Doble en memoria del cliente de Supabase usado por la API (solo para pruebas)."""
import copy
import re
import uuid
from types import SimpleNamespace


class Result(SimpleNamespace):
    pass


class _Not:
    def __init__(self, query):
        self._q = query

    def in_(self, column, values):
        values = [str(v) for v in values]
        self._q._filters.append(lambda r: str(r.get(column)) not in values and r.get(column) is not None)
        return self._q


class Query:
    def __init__(self, db, table):
        self._db = db
        self._table = table
        self._filters = []
        self._op = "select"
        self._payload = None
        self._single = False
        self._limit = None
        self._range = None
        self._count = None
        self._order = None

    # --- filtros ---
    def select(self, *_args, count=None, **_kw):
        self._count = count
        return self

    def eq(self, column, value):
        self._filters.append(lambda r: str(r.get(column)) == str(value))
        return self

    def in_(self, column, values):
        values = [str(v) for v in values]
        self._filters.append(lambda r: str(r.get(column)) in values)
        return self

    @property
    def not_(self):
        return _Not(self)

    def or_(self, expr):
        # Soporta "col.ilike.%x%,col2.ilike.%x%" y registra la expresión cruda.
        self._db.or_expressions.append(expr)
        clauses = []
        for part in expr.split(","):
            col, op, pattern = part.split(".", 2)
            assert op == "ilike", op
            needle = pattern.strip("%").lower()
            clauses.append((col, needle))
        self._filters.append(lambda r: any(needle in str(r.get(col) or "").lower() for col, needle in clauses))
        return self

    def order(self, column, desc=False):
        self._order = (column, desc)
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def limit(self, n):
        self._limit = n
        return self

    def single(self):
        self._single = True
        return self

    # --- escrituras ---
    def insert(self, payload):
        self._op, self._payload = "insert", payload
        return self

    def upsert(self, payload):
        self._op, self._payload = "upsert", payload
        return self

    def update(self, payload):
        self._op, self._payload = "update", payload
        return self

    def delete(self):
        self._op = "delete"
        return self

    def _match(self):
        rows = self._db.tables.setdefault(self._table, [])
        return [r for r in rows if all(f(r) for f in self._filters)]

    def execute(self):
        self._db.calls.append((self._table, self._op, copy.deepcopy(self._payload)))
        rows = self._db.tables.setdefault(self._table, [])
        if self._op in ("insert", "upsert"):
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            out = []
            for item in items:
                item = {"id": str(uuid.uuid4()), **item}
                rows[:] = [r for r in rows if r.get("id") != item["id"]]
                rows.append(item)
                out.append(copy.deepcopy(item))
            return Result(data=out, count=None)
        matched = self._match()
        if self._op == "update":
            for r in matched:
                r.update(self._payload)
            return Result(data=copy.deepcopy(matched), count=None)
        if self._op == "delete":
            rows[:] = [r for r in rows if r not in matched]
            return Result(data=copy.deepcopy(matched), count=None)
        data = copy.deepcopy(matched)
        if self._order:
            col, desc = self._order
            data.sort(key=lambda r: str(r.get(col) or ""), reverse=desc)
        total = len(data)
        if self._range:
            data = data[self._range[0]: self._range[1] + 1]
        if self._limit is not None:
            data = data[: self._limit]
        if self._single:
            if len(data) != 1:
                raise Exception("JSON object requested, multiple (or no) rows returned")
            return Result(data=data[0], count=total)
        return Result(data=data, count=total if self._count else None)


class FakeAdminAuth:
    def __init__(self, db):
        self._db = db

    def sign_out(self, jwt, scope="global"):
        self._db.revoked.add(jwt)

    def create_user(self, attrs):
        uid = str(uuid.uuid4())
        self._db.users[attrs["email"]] = {"id": uid, "password": attrs["password"]}
        return SimpleNamespace(user=SimpleNamespace(id=uid))

    def delete_user(self, user_id):
        self._db.deleted_users.append(user_id)


class FakeAuth:
    def __init__(self, db):
        self._db = db
        self.admin = FakeAdminAuth(db)

    def get_user(self, token):
        if token in self._db.revoked or token not in self._db.tokens:
            raise Exception("invalid JWT")
        return SimpleNamespace(user=SimpleNamespace(id=self._db.tokens[token]))

    def sign_in_with_password(self, creds):
        user = self._db.users.get(creds["email"])
        if not user or user["password"] != creds["password"]:
            raise Exception("Invalid login credentials")
        token = f"tok-{user['id']}"
        self._db.tokens[token] = user["id"]
        session = SimpleNamespace(
            access_token=token, refresh_token="refresh-secret", token_type="bearer",
            expires_in=3600, expires_at=0, user=SimpleNamespace(id=user["id"]),
        )
        return SimpleNamespace(session=session, user=session.user)

    def sign_up(self, creds):
        if creds["email"] in self._db.users:
            raise Exception("User already registered")
        uid = str(uuid.uuid4())
        self._db.users[creds["email"]] = {"id": uid, "password": creds["password"]}
        return SimpleNamespace(user=SimpleNamespace(id=uid), session=None)


class FakeDB:
    def __init__(self):
        self.tables = {}
        self.calls = []
        self.or_expressions = []
        self.tokens = {}
        self.revoked = set()
        self.users = {}
        self.deleted_users = []


class FakeClient:
    def __init__(self, db):
        self._db = db
        self.auth = FakeAuth(db)

    def table(self, name):
        return Query(self._db, name)
