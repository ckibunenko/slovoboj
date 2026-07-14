# -*- coding: utf-8 -*-
"""Unit тестови за src/turso_http.py — без мреже (urlopen је monkeypatched)."""
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import turso_http  # noqa: E402


class FakeResponse:
    def __init__(self, payload):
        self._body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def ok_payload(cols, rows):
    return {"results": [{"type": "ok", "response": {"type": "execute", "result": {
        "cols": [{"name": c} for c in cols], "rows": rows}}}]}


def ok_batch_payload(statement_count):
    step_count = statement_count + 3  # BEGIN + statements + COMMIT + ROLLBACK
    empty = {"cols": [], "rows": [], "affected_row_count": 1}
    return {"results": [{"type": "ok", "response": {
        "type": "batch", "result": {
            "step_results": [empty] * (step_count - 1) + [None],
            "step_errors": [None] * step_count,
        }}}]}


class TestEncodeDecode(unittest.TestCase):
    def test_round_trip_text(self):
        arg = turso_http._encode_arg("здраво")
        self.assertEqual(turso_http._decode_cell(arg), "здраво")

    def test_round_trip_int(self):
        arg = turso_http._encode_arg(42)
        self.assertEqual(turso_http._decode_cell(arg), 42)

    def test_round_trip_float(self):
        arg = turso_http._encode_arg(1.5)
        self.assertEqual(turso_http._decode_cell(arg), 1.5)

    def test_round_trip_none(self):
        arg = turso_http._encode_arg(None)
        self.assertIsNone(turso_http._decode_cell(arg))

    def test_unsupported_type_raises(self):
        with self.assertRaises(TypeError):
            turso_http._encode_arg(object())


class TestToHttps(unittest.TestCase):
    def test_libsql_prefix_rewritten(self):
        self.assertEqual(turso_http._to_https("libsql://x.turso.io"),
                         "https://x.turso.io")

    def test_https_left_as_is(self):
        self.assertEqual(turso_http._to_https("https://x.turso.io"),
                         "https://x.turso.io")

    def test_unknown_scheme_rejected(self):
        with self.assertRaises(ValueError):
            turso_http._to_https("ftp://x.turso.io")


class TestTursoConnection(unittest.TestCase):
    def test_execute_fetchone_decodes_row(self):
        payload = ok_payload(["id"], [[{"type": "text", "value": "abc"}]])
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)):
            cur = con.execute("SELECT id FROM games WHERE id = ?", ("abc",))
        self.assertEqual(cur.fetchone(), ("abc",))
        self.assertIsNone(cur.fetchone())

    def test_commit_is_noop(self):
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        con.commit()  # не сме да баци

    def test_batch_sends_one_atomic_immediate_transaction(self):
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        payload = ok_batch_payload(2)
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResponse(payload)) as urlopen:
            cursors = con.batch([
                ("INSERT INTO t VALUES (?)", (1,)),
                ("UPDATE t SET x = ?", (2,)),
            ])
        self.assertEqual(len(cursors), 2)
        self.assertEqual(urlopen.call_count, 1)
        request_body = json.loads(urlopen.call_args.args[0].data)
        batch = request_body["requests"][0]
        self.assertEqual(batch["type"], "batch")
        steps = batch["batch"]["steps"]
        self.assertEqual(steps[0]["stmt"]["sql"], "BEGIN IMMEDIATE")
        self.assertEqual(steps[1]["condition"], {"type": "ok", "step": 0})
        self.assertEqual(steps[-2]["stmt"]["sql"], "COMMIT")
        self.assertEqual(steps[-1]["stmt"]["sql"], "ROLLBACK")
        self.assertEqual(steps[-1]["condition"], {
            "type": "not", "cond": {"type": "is_autocommit"}})

    def test_batch_reports_failing_statement_index(self):
        payload = ok_batch_payload(2)
        result = payload["results"][0]["response"]["result"]
        result["step_results"][2] = None
        result["step_errors"][2] = {"message": "write failed"}
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResponse(payload)):
            with self.assertRaises(turso_http.TursoBatchError) as raised:
                con.batch([("INSERT INTO t VALUES (1)", ()),
                           ("INSERT INTO t VALUES (2)", ())])
        self.assertEqual(raised.exception.statement_index, 1)

    def test_error_result_raises(self):
        payload = {"results": [{"type": "error", "error": {"message": "boom"}}]}
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        with mock.patch("urllib.request.urlopen", return_value=FakeResponse(payload)):
            with self.assertRaises(turso_http.TursoHTTPError):
                con.execute("SELECT 1")

    def test_network_error_raises(self):
        con = turso_http.TursoConnection("https://x.turso.io", "tok")
        with mock.patch("urllib.request.urlopen",
                        side_effect=urllib.error.URLError("no route")):
            with self.assertRaises(turso_http.TursoHTTPError):
                con.execute("SELECT 1")


if __name__ == "__main__":
    unittest.main()
