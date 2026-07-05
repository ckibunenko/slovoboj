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
        self.rowcount = len(self._rows)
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

    def execute(self, sql, params=()):
        body = {
            "requests": [
                {"type": "execute",
                 "stmt": {"sql": sql, "args": [_encode_arg(p) for p in params]}},
                {"type": "close"},
            ]
        }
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
        results = payload.get("results") or []
        if not results:
            raise TursoHTTPError("Turso одговор без резултата")
        first = results[0]
        if first.get("type") == "error":
            message = (first.get("error") or {}).get("message", "непозната Turso грешка")
            raise TursoHTTPError(message)
        result = (first.get("response") or {}).get("result") or {}
        return TursoCursor(result)

    def commit(self):
        pass
