# -*- coding: utf-8 -*-
"""Танак HTTP клијент за Turso (libSQL) /v2/pipeline API, без спољних
зависности. Дуплира само онај подскуп sqlite3.Connection/Cursor интерфејса
који OnlineStore користи: con.execute(sql, params).fetchone() и con.commit().
"""
import base64
import json
import urllib.error
import urllib.request


class TursoHTTPError(Exception):
    """Мрежна грешка или грешка коју је Turso пријавио за упит."""


class TursoBatchError(TursoHTTPError):
    """Грешка једног statement-а у атомском batch-у."""

    def __init__(self, message, statement_index=None):
        super().__init__(message)
        self.statement_index = statement_index


def _to_https(url):
    if url.startswith("libsql://"):
        return "https://" + url[len("libsql://"):]
    if url.startswith("https://"):
        return url
    raise ValueError(f"непозната Turso URL шема: {url}")


def _encode_arg(value):
    if value is None:
        return {"type": "null"}
    if isinstance(value, bool):
        return {"type": "integer", "value": str(int(value))}
    if isinstance(value, int):
        return {"type": "integer", "value": str(value)}
    if isinstance(value, float):
        return {"type": "float", "value": value}
    if isinstance(value, str):
        return {"type": "text", "value": value}
    if isinstance(value, (bytes, bytearray)):
        return {"type": "blob", "base64": base64.b64encode(bytes(value)).decode("ascii")}
    raise TypeError(f"неподржан тип аргумента: {type(value)!r}")


def _decode_cell(cell):
    kind = cell.get("type")
    if kind == "null":
        return None
    if kind == "integer":
        return int(cell["value"])
    if kind == "float":
        return float(cell["value"])
    if kind == "text":
        return cell["value"]
    if kind == "blob":
        return base64.b64decode(cell["base64"])
    raise TursoHTTPError(f"непознат тип ћелије у Turso одговору: {kind!r}")


class TursoCursor:
    def __init__(self, result):
        cols = result.get("cols") or []
        rows = result.get("rows") or []
        self._rows = [tuple(_decode_cell(cell) for cell in row) for row in rows]
        self._index = 0
        self.rowcount = int(result.get("affected_row_count", len(self._rows)))
        self._col_names = [c.get("name") for c in cols]

    def fetchone(self):
        if self._index >= len(self._rows):
            return None
        row = self._rows[self._index]
        self._index += 1
        return row


class TursoConnection:
    def __init__(self, database_url, auth_token, timeout=10):
        self._endpoint = _to_https(database_url).rstrip("/") + "/v2/pipeline"
        self._token = auth_token
        self._timeout = timeout

    @staticmethod
    def _stmt(sql, params=()):
        return {"sql": sql, "args": [_encode_arg(p) for p in params]}

    def _post(self, body):
        req = urllib.request.Request(
            self._endpoint,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as err:
            raise TursoHTTPError(f"Turso мрежна грешка: {err}") from err
        except json.JSONDecodeError as err:
            raise TursoHTTPError(f"Turso неисправан одговор: {err}") from err
        return payload

    @staticmethod
    def _error_message(error):
        return (error or {}).get("message", "непозната Turso грешка")

    def execute(self, sql, params=()):
        body = {
            "requests": [
                {"type": "execute", "stmt": self._stmt(sql, params)},
                {"type": "close"},
            ]
        }
        payload = self._post(body)
        results = payload.get("results") or []
        if not results:
            raise TursoHTTPError("Turso одговор без резултата")
        first = results[0]
        if first.get("type") == "error":
            raise TursoHTTPError(self._error_message(first.get("error")))
        result = (first.get("response") or {}).get("result") or {}
        return TursoCursor(result)

    def batch(self, statements, mode="immediate"):
        """Извршава statement-е у једној атомској Hrana batch трансакцији."""
        if mode not in ("deferred", "immediate", "exclusive"):
            raise ValueError(f"непознат transaction mode: {mode}")
        statements = list(statements)
        begin = f"BEGIN {mode.upper()}"
        steps = [{"stmt": self._stmt(begin)}]
        previous = 0
        for sql, params in statements:
            steps.append({
                "condition": {"type": "ok", "step": previous},
                "stmt": self._stmt(sql, params),
            })
            previous = len(steps) - 1
        steps.append({
            "condition": {"type": "ok", "step": previous},
            "stmt": self._stmt("COMMIT"),
        })
        steps.append({
            "condition": {"type": "not", "cond": {"type": "is_autocommit"}},
            "stmt": self._stmt("ROLLBACK"),
        })
        payload = self._post({
            "requests": [
                {"type": "batch", "batch": {"steps": steps}},
                {"type": "close"},
            ]
        })
        results = payload.get("results") or []
        if not results:
            raise TursoHTTPError("Turso одговор без резултата")
        first = results[0]
        if first.get("type") == "error":
            raise TursoBatchError(self._error_message(first.get("error")))
        result = (first.get("response") or {}).get("result") or {}
        step_errors = result.get("step_errors") or []
        for step_index, error in enumerate(step_errors):
            if error is None:
                continue
            statement_index = step_index - 1 if 1 <= step_index <= len(statements) else None
            raise TursoBatchError(self._error_message(error), statement_index)
        step_results = result.get("step_results") or []
        cursors = []
        for step_index in range(1, len(statements) + 1):
            step_result = step_results[step_index] if step_index < len(step_results) else None
            cursors.append(TursoCursor(step_result or {}))
        return cursors

    def commit(self):
        pass
