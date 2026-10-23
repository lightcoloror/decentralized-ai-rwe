"""Acceptance-level tests for the reference implementation. Run: python3 -m unittest -v test_reference

Every test builds throw-away instances in a temp dir. No network, no real data, injected time.
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

REF = Path(__file__).resolve().parent
sys.path.insert(0, str(REF))

import cards  # noqa: E402
from cards import (ALERT_SUFFIX, MacOSNotifier, RecordingNotifier, card_state, current_sensitivity,  # noqa: E402
                   load_card, open_startrack, recompute, set_sensitivity, sync)
from dynamic import DynamicConfig, evaluate_dynamic  # noqa: E402
from h1_common import (DictionaryRegistry, H1Error, _parse_dictionary, apply_rule, build_payload,  # noqa: E402
                       canonical_bytes, canonical_decimal, canonical_json, content_digest, encode_export,
                       init_instance, load_dictionary, make_observation_id, parse_decimal, parse_instant,
                       sha256_hex, strict_loads)
from rules import RulePack, Value, compare, eval_rule, k_of_n, tri_and, tri_or  # noqa: E402
from sqlite_util import open_db  # noqa: E402
import startorch_outbox  # noqa: E402
from startorch_outbox import (DDL as TORCH_DDL, ObservationInput, SCHEMA_ID as TORCH_SCHEMA,  # noqa: E402
                              append_observations, export_pending, open_startorch, repair_exports,
                              retract_observation, save_batch)
from startorch_table import parse_table, unique_key_for_lab  # noqa: E402

NOW = "2026-10-12T09:00:00+08:00"
DICT_PATH = REF / "h1-dictionary-0.1.json"


def registry() -> DictionaryRegistry:
    return DictionaryRegistry([load_dictionary(DICT_PATH)])


def load_json(name: str):
    return strict_loads((REF / name).read_text("utf-8"))


CASES = load_json("synthetic_cases.json")
RULEPACK = load_json("sjia-rulepack-0.1.json")
DYNAMIC = load_json("dynamic-config-0.1.json")


def syn(code, value, unit, at, comparator=None, role="INSTANT", ref="SYN:test"):
    temporal = {"role": "INSTANT", "observed_at": at} if role == "INSTANT" else \
        {"role": "DAY", "observed_date": at, "tz": "Asia/Shanghai"} if role == "DAY" else {"role": "UNKNOWN"}
    return ObservationInput(unique_key_for_lab(code, temporal, ref), code, value, comparator, unit, temporal,
                            "SYNTHETIC", ref, "SYNTHETIC")


def case_items(case_id: str, index: int) -> list:
    case = CASES["cases"][case_id]
    tp = case["timepoints"][index]
    items = []
    for code, spec in tp["values"].items():
        items.append(syn(code, spec[0], spec[1], tp["at"], spec[2] if len(spec) > 2 else None,
                         ref=f"SYN:{case_id}:t{index + 1}:{code}"))
    for code, value in dict(CASES["base_flags"], **case.get("flags", {})).items():
        items.append(syn(code, value, None, tp["at"], ref=f"SYN:{case_id}:t{index + 1}:{code}"))
    return items


class Env:
    """One instance with both sides open, like the two apps running on one machine."""

    def __init__(self, root: Path, instance_id: str = "demo-case", kind: str = "DEMO", data_policy=None):
        self.registry = registry()
        self.ctx = init_instance(root, instance_id, kind, "Asia/Shanghai", "测试实例", NOW, data_policy)
        self.torch = open_startorch(self.ctx)
        self.track = open_startrack(self.ctx)
        self.notifier = RecordingNotifier()
        self.card = self.load_card("MEDIUM") if kind == "DEMO" else None

    def load_card(self, sensitivity):
        return load_card(self.registry, self.ctx, RULEPACK, DYNAMIC, sensitivity)

    def save(self, items, batch="B1"):
        return save_batch(self.torch, self.ctx, self.registry, items, batch_id=batch, request_id="R-" + batch,
                          saved_at=NOW)

    def export(self, **kw):
        return export_pending(self.torch, self.ctx, exported_at=NOW, **kw)

    def sync(self):
        return sync(self.track, self.ctx, self.registry, self.card, now=NOW, notifiers=[self.notifier])

    def recompute(self, **kw):
        return recompute(self.track, self.ctx, self.card, now=NOW, notifiers=[self.notifier], **kw)

    def state(self):
        return card_state(self.track, self.ctx, self.card)

    def tp(self, date):
        return next(t for t in self.state()["timepoints"] if t["tp"] == date)

    def save_case(self, case_id):
        for index in range(len(CASES["cases"][case_id]["timepoints"])):
            self.save(case_items(case_id, index), batch=f"{case_id}-t{index + 1}")
            self.export()
            self.sync()

    def craft_export(self, commit_id, rows):
        """Writes one commit package directly, simulating a faulty or malicious exporter."""
        texts = [(seq, canonical_json(p), sha256_hex(canonical_bytes(p))) for seq, p in rows]
        data_name, data, manifest_name, manifest = encode_export(self.ctx.instance_id, commit_id, texts)
        (self.ctx.exchange_dir / data_name).write_bytes(data)
        (self.ctx.exchange_dir / manifest_name).write_bytes(manifest)

    def payload(self, code="TG", value="2.03", unit="mmol/L", rev=1, key="k1"):
        temporal = {"role": "INSTANT", "observed_at": "2026-10-06T08:00:00+08:00"}
        return build_payload(self.registry, self.ctx, observation_id=make_observation_id(self.ctx.instance_id, key),
                             revision=rev, status="ACTIVE", code=code, value_raw=value, comparator=None,
                             unit_raw=unit, temporal=temporal, source_kind="SYNTHETIC", source_ref="SYN:craft",
                             trust_tier="SYNTHETIC", batch_id="B", request_id="R", saved_at=NOW)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "PTDS-instances"
        self._envs = []

    def tearDown(self):
        for e in self._envs:
            e.torch.close()
            e.track.close()
        self._tmp.cleanup()

    def env(self, instance_id="demo-case", kind="DEMO", data_policy=None):
        e = Env(self.root, instance_id, kind, data_policy)
        self._envs.append(e)
        return e


# =============================================================================== canonical forms

class TestCanonical(unittest.TestCase):
    def test_decimal_grammar(self):
        for good in ("0", "2.03", "-1.30", "4200", "0.0001"):
            parse_decimal(good)
        for bad in ("1e3", "+1", "01", ".5", "5.", "1,500", "NaN", " 1", "", "−1", "1" * 33, 5, None):
            with self.assertRaises(H1Error, msg=repr(bad)) as cm:
                parse_decimal(bad)
            self.assertEqual(cm.exception.code, "VALUE_INVALID")

    def test_canonical_decimal(self):
        self.assertEqual(canonical_decimal(Decimal("2.030")), "2.03")
        self.assertEqual(canonical_decimal(Decimal("300.0")), "300")
        self.assertEqual(canonical_decimal(Decimal("-0.00")), "0")
        self.assertEqual(canonical_decimal(Decimal("1E+2")), "100")

    def test_conversions(self):
        cases = [("SCALE:88.57", "2.03", "179.7971"), ("SCALE:88.57", "1.76", "155.8832"),
                 ("SCALE:88.57", "1.77", "156.7689"), ("SCALE:88.57", "3.0", "265.71"),
                 ("SCALE:100", "3.0", "300"), ("SCALE:10", "8.5", "85"), ("F_TO_C:Q4", "101.3", "38.5"),
                 ("F_TO_C:Q4", "100.4", "38"), ("F_TO_C:Q4", "99.0", "37.2222"), ("F_TO_C:Q4", "98.6", "37")]
        for rule, raw, expected in cases:
            self.assertEqual(canonical_decimal(apply_rule(rule, parse_decimal(raw))), expected, (rule, raw))

    def test_json_rules(self):
        with self.assertRaises(TypeError):
            canonical_json({"x": 1.5})
        for bad in ('{"a":1,"a":2}', '{"a":1.0}', '{"a":NaN}'):
            with self.assertRaises(ValueError):
                strict_loads(bad)
        self.assertEqual(canonical_json({"b": "铁", "a": None}), '{"a":null,"b":"铁"}')

    def test_instant_format(self):
        parse_instant("2026-10-01T08:00:00+08:00")
        parse_instant("2026-10-01T08:00:00.123+08:00")
        for bad in ("2026-10-01T08:00:00Z", "2026-10-01T08:00+08:00", "2026-10-01T08:00:00.5+08:00",
                    "2026-10-01 08:00:00+08:00", "2026-02-30T08:00:00+08:00",
                    "2026-10-01T08:00:00+00:60", "2026-10-01T08:00:00-00:00", "2026-10-01T08:00:00+15:00"):
            with self.assertRaises(H1Error, msg=bad):
                parse_instant(bad)

    def test_dictionary_pin_and_superset(self):
        tampered = Path(tempfile.mkdtemp()) / "d.json"
        tampered.write_bytes(DICT_PATH.read_bytes().replace(b'"FROZEN"', b'"FROZEN "'))
        with self.assertRaises(H1Error) as cm:
            load_dictionary(tampered)
        self.assertEqual(cm.exception.code, "DICTIONARY_PIN_MISMATCH")
        base = strict_loads(DICT_PATH.read_text("utf-8"))
        newer = strict_loads(DICT_PATH.read_text("utf-8"))
        newer["version"] = "0.2"
        newer["codes"]["TG"]["unit_canonical"] = "mmol/L"
        newer["codes"]["TG"]["units"]["mmol/L"] = "IDENTITY"
        d1 = _parse_dictionary(canonical_bytes(base), "x")
        d2 = _parse_dictionary(canonical_bytes(newer), "y")
        with self.assertRaises(H1Error) as cm:
            DictionaryRegistry([d1, d2])
        self.assertEqual(cm.exception.code, "DICTIONARY_INCOMPATIBLE")

    def test_unit_literals_are_exact(self):
        ferritin = registry().current.codes["FERRITIN"]
        self.assertEqual(ferritin.rule_for("μg/L"), "IDENTITY")   # GREEK SMALL LETTER MU
        self.assertEqual(ferritin.rule_for("µg/L"), "IDENTITY")   # MICRO SIGN
        for bad in ("mcg/L", "ng/ML", " ng/mL", None):
            with self.assertRaises(H1Error):
                ferritin.rule_for(bad)


# =============================================================================== H1 handoff

class TestH1(TempDirTest):
    def test_ac_h1_01_roundtrip_identity(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()
        summary = e.sync()["import"]
        self.assertEqual((summary.inserted, summary.commits_imported, summary.error), (12, 1, None))
        outbox = e.torch.execute("SELECT observation_id, revision, payload FROM h1_outbox ORDER BY seq").fetchall()
        inbox = e.track.execute("SELECT observation_id, revision, payload FROM h1_inbox ORDER BY source_seq").fetchall()
        self.assertEqual(outbox, inbox)

    def test_ac_h1_02_logs_and_pinned_inputs(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()
        e.sync()
        self.assertEqual(e.torch.execute("SELECT count(*), max(commit_id) FROM h1_export_log").fetchone(), (1, 1))
        self.assertEqual(e.track.execute("SELECT commit_id, count, inserted FROM h1_import_log").fetchone(), (1, 12, 12))
        pinned = set(e.track.execute("SELECT observation_id, revision FROM run_input").fetchall())
        inbox = set(e.track.execute("SELECT observation_id, revision FROM h1_inbox").fetchall())
        self.assertEqual(pinned, inbox)

    def test_ac_h1_04_decimal_and_day_survive(self):
        e = self.env()
        e.save([syn("TG", "2.03", "mmol/L", "2026-10-06T08:00:00+08:00"),
                syn("FIB", "3.0", "g/L", "2026-10-06", role="DAY")])
        e.export()
        e.sync()
        rows = {p["code"]: p for p in (strict_loads(t) for (t,) in e.track.execute("SELECT payload FROM h1_inbox"))}
        self.assertEqual((rows["TG"]["value_raw"], rows["TG"]["value_canonical"]), ("2.03", "179.7971"))
        self.assertEqual(rows["FIB"]["temporal"], {"role": "DAY", "observed_date": "2026-10-06", "tz": "Asia/Shanghai"})
        self.assertEqual([t["tp"] for t in e.state()["timepoints"]], ["2026-10-06"])

    def test_ac_h1_05_zero_cross_directory_writes(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()

        def listing():
            return sorted((p.name, p.read_bytes(), p.stat().st_mtime_ns) for p in e.ctx.exchange_dir.iterdir())
        before = listing()
        e.sync()
        e.sync()
        self.assertEqual(before, listing())
        for name in ["startrack_import.py", "cards.py", "rules.py", "dynamic.py", "startrack_server.py"]:
            text = (REF / name).read_text("utf-8")
            for forbidden in ("startorch_db", "startorch.db", "h1_outbox", "formal_observation", "write_new"):
                self.assertNotIn(forbidden, text, f"{name} must not touch 星炬 storage")
        for name in ["startorch_outbox.py", "startorch_table.py"]:
            text = (REF / name).read_text("utf-8")
            for forbidden in ("startrack_db", "startrack.db", "h1_inbox"):
                self.assertNotIn(forbidden, text, f"{name} must not touch 星轨 storage")

    def test_ac_h1_06_dictionary_miss(self):
        e = self.env()
        with self.assertRaises(H1Error) as cm:
            e.save([syn("ALT", "40", "U/L", "2026-10-06T08:00:00+08:00")])
        self.assertEqual(cm.exception.code, "CODE_UNKNOWN")
        self.assertEqual(e.torch.execute("SELECT count(*) FROM h1_outbox").fetchone()[0], 0)
        bad = e.payload()
        bad["code"] = "ALT"
        bad["content_digest"] = content_digest(bad)
        e.craft_export(1, [(1, e.payload(key="ok")), (2, bad)])
        summary = e.sync()["import"]
        self.assertEqual((summary.inserted, summary.cursor, summary.error["code"]), (0, 0, "ROW_INVALID"))
        self.assertIn("CODE_UNKNOWN", summary.error["detail"])

    def test_ac_h1_07_idempotent_resync_and_reexport(self):
        e = self.env()
        e.save(case_items("C2", 0), batch="t1")
        e.export()
        e.sync()
        self.assertEqual(e.sync()["import"].commits_imported, 0)
        self.assertEqual([r["outcome"] for r in repair_exports(e.torch, e.ctx, exported_at=NOW)], ["EXISTS_SAME"])
        self.assertEqual(e.sync()["import"].commits_imported, 0)
        # 每次启动都复核：文件原样、和上次记下的一样就不再追加交接记录（不随重启变多）
        rows = e.torch.execute("SELECT count(*) FROM h1_export_log").fetchone()[0]
        for _ in range(3):
            repair_exports(e.torch, e.ctx, exported_at=NOW)
        self.assertEqual(e.torch.execute("SELECT count(*) FROM h1_export_log").fetchone()[0], rows)

    def test_aud02_one_commit_is_one_package_never_split(self):
        e = self.env()
        filler = [syn("LDH", str(100 + i), "U/L", f"2026-09-{1 + i % 28:02d}T{i // 28:02d}:00:00+08:00")
                  for i in range(489)]
        e.save(filler, batch="filler")
        e.save(case_items("C2", 2), batch="t3")
        files = [r["file"] for r in e.export()]
        self.assertEqual(files, ["h1-c000000000001.jsonl", "h1-c000000000002.jsonl"])
        self.assertEqual(e.torch.execute("SELECT commit_id, count FROM h1_commit").fetchall(), [(1, 489), (2, 12)])
        hidden = Path(self._tmp.name) / "late"
        hidden.mkdir()
        for p in e.ctx.exchange_dir.glob("h1-c000000000002*"):
            p.rename(hidden / p.name)  # commit 2 not yet visible: t3 must not be half-computed
        e.sync()
        self.assertNotIn("2026-10-06", [t["tp"] for t in e.state()["timepoints"]])
        for p in hidden.iterdir():
            p.rename(e.ctx.exchange_dir / p.name)
        e.sync()
        self.assertEqual((e.tp("2026-10-06")["status"], e.tp("2026-10-06")["level"]), ("FRESH", "ALERT"))

    def test_row_digest_always_recomputed(self):
        e = self.env()
        good = e.payload(code="FERRITIN", value="450", unit="ng/mL", key="f")
        texts = [(1, canonical_json(good), sha256_hex(canonical_bytes(good)))]
        data_name, data, manifest_name, _ = encode_export(e.ctx.instance_id, 1, texts)
        data = data.replace(b'"value_raw":"450"', b'"value_raw":"451"')  # payload changed, declared sha kept
        manifest = strict_loads(_.decode())
        manifest["file_sha256"] = sha256_hex(data)
        (e.ctx.exchange_dir / data_name).write_bytes(data)
        (e.ctx.exchange_dir / manifest_name).write_bytes(canonical_bytes(manifest) + b"\n")
        self.assertEqual(e.sync()["import"].error["code"], "ROW_DIGEST_MISMATCH")

    def test_ac_h1_08_tamper_is_rejected(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()
        data = next(e.ctx.exchange_dir.glob("*.jsonl"))
        data.write_bytes(data.read_bytes().replace(b'"value_raw":"450"', b'"value_raw":"451"'))
        summary = e.sync()["import"]
        self.assertEqual((summary.error["code"], summary.cursor), ("FILE_DIGEST_MISMATCH", 0))
        self.assertEqual(e.track.execute("SELECT count(*) FROM h1_inbox").fetchone()[0], 0)
        self.assertEqual(e.track.execute("SELECT code FROM h1_sync_error").fetchall(), [("FILE_DIGEST_MISMATCH",)])

    def test_aud06_damaged_file_is_repaired_without_overwrite(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()
        data = e.ctx.exchange_dir / "h1-c000000000001.jsonl"
        damaged = data.read_bytes()[:-20] + b"\n"
        data.write_bytes(damaged)
        self.assertEqual(e.sync()["import"].error["code"], "FILE_DIGEST_MISMATCH")
        self.assertEqual([r["outcome"] for r in repair_exports(e.torch, e.ctx, exported_at=NOW)], ["REPAIRED"])
        self.assertEqual(data.read_bytes(), damaged)  # damaged original kept, never overwritten
        summary = e.sync()["import"]
        self.assertEqual((summary.error, summary.inserted), (None, 12))

    def test_ac_h1_09_gap_stops_and_repair_recovers(self):
        e = self.env()
        e.save(case_items("C2", 0), batch="t1")
        e.save(case_items("C2", 1), batch="t2")
        e.export()
        hidden = Path(self._tmp.name) / "hidden"
        hidden.mkdir()
        for p in e.ctx.exchange_dir.glob("h1-c000000000001*"):
            p.rename(hidden / p.name)  # the test harness removes files; the product never deletes
        summary = e.sync()["import"]
        self.assertEqual((summary.error["code"], summary.cursor), ("COMMIT_GAP", 0))
        self.assertTrue(e.state()["h1"]["outdated"])
        repair_exports(e.torch, e.ctx, exported_at=NOW)
        summary = e.sync()["import"]
        self.assertEqual((summary.error, summary.cursor, summary.inserted), (None, 2, 24))

    def test_ac_h1_10_instance_mismatch(self):
        a, b = self.env("demo-a"), self.env("demo-b")
        a.save(case_items("C2", 0))
        a.export()
        for p in a.ctx.exchange_dir.glob("h1-*"):
            (b.ctx.exchange_dir / p.name).write_bytes(p.read_bytes())
        self.assertEqual(b.sync()["import"].error["code"], "INSTANCE_MISMATCH")

    def test_ac_h1_11_crash_reexport_and_conflict(self):
        e = self.env()
        e.save(case_items("C2", 0))
        rows = e.torch.execute("SELECT seq, payload, payload_sha256 FROM h1_outbox ORDER BY seq").fetchall()
        data_name, data, _, _ = encode_export(e.ctx.instance_id, 1, rows)
        (e.ctx.exchange_dir / data_name).write_bytes(data)  # crash happened after the data file was published
        self.assertEqual(e.export()[0]["outcome"], "WRITTEN")  # manifest completed, data EXISTS_SAME
        e.save(case_items("C2", 1), batch="t2")
        (e.ctx.exchange_dir / "h1-c000000000002.jsonl").write_bytes(b"garbage\n")  # foreign bytes hold the name
        result = e.export()
        self.assertEqual((result[0]["outcome"], result[0]["file"]), ("REPAIRED", "h1-c000000000002.r1.jsonl"))
        self.assertEqual((e.ctx.exchange_dir / "h1-c000000000002.jsonl").read_bytes(), b"garbage\n")
        self.assertEqual(e.sync()["import"].cursor, 2)

    def test_aud10_publish_never_replaces(self):
        target = Path(self._tmp.name) / "x.jsonl"
        target.write_bytes(b"competitor")
        self.assertEqual(startorch_outbox.write_new(target, b"mine"), "CONFLICT")
        self.assertEqual(target.read_bytes(), b"competitor")
        self.assertEqual(startorch_outbox.write_new(target, b"competitor"), "EXISTS_SAME")

    def test_ac_h1_12_bad_row_blocks_commit_and_marks_results_unverified(self):
        e = self.env()
        good = e.payload(code="FERRITIN", value="450", unit="ng/mL", key="f")
        e.craft_export(1, [(1, good)])
        e.sync()
        self.assertEqual(e.tp("2026-10-06")["status"], "FRESH")
        for commit, bad in ((2, dict(good, revision="2", value_raw="900", value_canonical="900")),
                            (2, dict(good, revision=2, value_raw="900", value_canonical="9000"))):
            bad["content_digest"] = content_digest(bad)
            for p in e.ctx.exchange_dir.glob("h1-c000000000002*"):
                p.rename(Path(self._tmp.name) / (p.name + str(id(bad))))
            e.craft_export(commit, [(2, bad)])
            summary = e.sync()["import"]
            self.assertEqual((summary.error["code"], summary.cursor), ("ROW_INVALID", 1))
            state = e.state()
            self.assertEqual((state["h1"]["outdated"], e.tp("2026-10-06")["status"], state["current"]["outdated"]),
                             (True, "UNVERIFIED", True))

    def test_aud05_revision_chain_never_polluted(self):
        e = self.env()
        e.craft_export(1, [(1, e.payload(code="FERRITIN", value="450", unit="ng/mL", key="f"))])
        e.sync()
        e.craft_export(2, [(2, e.payload(code="FERRITIN", value="500", unit="ng/mL", key="f", rev=3))])
        self.assertEqual(e.sync()["import"].error["code"], "REVISION_GAP")
        self.assertEqual([r for (r,) in e.track.execute("SELECT revision FROM h1_inbox")], [1])

    def test_unchanged_resave_and_request_ledger(self):
        e = self.env()
        e.save(case_items("C2", 0), batch="a")
        self.assertEqual({r.outcome for r in e.save(case_items("C2", 0), batch="b")}, {"UNCHANGED"})
        self.assertEqual(e.torch.execute("SELECT count(*) FROM h1_outbox").fetchone()[0], 12)
        self.assertEqual(e.torch.execute("SELECT count(*), count(commit_id) FROM save_request").fetchone(), (2, 1))
        replay = e.save(case_items("C2", 0), batch="a")  # same request again: stored result, nothing new
        self.assertEqual({r.outcome for r in replay}, {"CREATED"})
        with self.assertRaises(H1Error) as cm:
            e.save(case_items("C2", 1), batch="a")  # same request_id, different content
        self.assertEqual(cm.exception.code, "REQUEST_CONFLICT")

    def test_append_inside_caller_transaction_only(self):
        e = self.env()
        with self.assertRaises(H1Error) as cm:
            append_observations(e.torch, e.ctx, e.registry, case_items("C2", 0), batch_id="x", request_id="x",
                                saved_at=NOW)
        self.assertEqual(cm.exception.code, "TRANSACTION_REQUIRED")
        e.torch.execute("BEGIN IMMEDIATE")  # e.g. the existing GovernanceStore.transaction()
        append_observations(e.torch, e.ctx, e.registry, case_items("C2", 0), batch_id="x", request_id="x",
                            saved_at=NOW)
        e.torch.execute("ROLLBACK")  # the formal save failed: no outbox row may survive
        self.assertEqual(e.torch.execute("SELECT count(*) FROM h1_outbox").fetchone()[0], 0)

    def test_table_adapter_and_provenance_only_change(self):
        e = self.env()
        csv_text = "code,value,unit,comparator,observed_at,observed_date,tz\n" + "".join(
            f"{code},{spec[0]},{spec[1]},,2026-10-01T08:00:00+08:00,,\n"
            for code, spec in CASES["cases"]["C2"]["timepoints"][0]["values"].items())
        batch, items = parse_table(csv_text.encode(), e.ctx)
        self.assertEqual({i.source_kind for i in items}, {"SYNTHETIC"})
        self.assertEqual({r.outcome for r in e.save(items, batch=batch)}, {"CREATED"})
        batch2, items2 = parse_table((csv_text + "\n").encode(), e.ctx)  # another file, same values
        self.assertNotEqual(batch, batch2)
        self.assertEqual({r.outcome for r in e.save(items2, batch=batch2)}, {"UNCHANGED"})
        with self.assertRaises(H1Error):
            parse_table(b"code,value\nFERRITIN,1\n", e.ctx)
        with self.assertRaises(H1Error):
            parse_table(b"code,value,unit,comparator,observed_at,observed_date,tz\n"
                        b"FERRITIN,1,ng/mL,,2026-10-01T08:00:00+08:00,2026-10-01,Asia/Shanghai\n", e.ctx)

    def test_input_rejections(self):
        e = self.env()
        for item, code in [
                (syn("SCD25", "3000", "pg/mL", "2026-10-06T08:00:00+08:00"), "UNIT_UNSUPPORTED"),
                (syn("TEMP", "39", "°C", "2026-10-06T08:00:00+08:00", comparator=">"), "COMPARATOR_NOT_ALLOWED"),
                (syn("FEVER", "yes", None, "2026-10-06T08:00:00+08:00"), "VALUE_INVALID")]:
            with self.assertRaises(H1Error) as cm:
                e.save([item], batch=f"rej-{code}-{item.value_raw}-{item.temporal.get('observed_at')}")
            self.assertEqual(cm.exception.code, code)
        self.assertEqual(e.torch.execute("SELECT count(*) FROM h1_outbox").fetchone()[0], 0)

    def test_aud16_out_of_range_integers_become_stable_errors(self):
        e = self.env()
        p = e.payload(code="FERRITIN", value="450", unit="ng/mL", key="f")
        p["revision"] = 10**30
        p["content_digest"] = content_digest(p)
        e.craft_export(1, [(1, p)])
        summary = e.sync()["import"]
        self.assertEqual(summary.error["code"], "ROW_INVALID")
        self.assertIn("REVISION_INVALID", summary.error["detail"])

    def test_instance_kind_guards(self):
        open_real = self.env("real-open", "REAL")   # HR-06: default accepts both natures
        open_real.save([syn("FERRITIN", "450", "ng/mL", "2026-10-01T08:00:00+08:00")])
        load_card(open_real.registry, open_real.ctx, RULEPACK, DYNAMIC, "MEDIUM")  # no CARD_NOT_ENABLED
        real = self.env("real-main", "REAL", {"accept": ["REAL"]})
        with self.assertRaises(H1Error) as cm:
            real.save([syn("FERRITIN", "450", "ng/mL", "2026-10-01T08:00:00+08:00")])
        self.assertEqual(cm.exception.code, "SYNTHETIC_IN_REAL")
        temporal = {"role": "DAY", "observed_date": "2026-10-01", "tz": "Asia/Shanghai"}
        wearable_temp = ObservationInput("OURA|x|2026-10-01|TEMP", "TEMP", "37.1", None, "°C", temporal,
                                         "DEVICE_OURA", "OURA:x", "DEVICE_CONSUMER")
        with self.assertRaises(H1Error) as cm:
            real.save([wearable_temp], batch="w")
        self.assertEqual(cm.exception.code, "SOURCE_CODE_MISMATCH")
        demo = self.env("demo-x", "DEMO", {"accept": ["SYNTHETIC"]})
        lab = ObservationInput("LAB|FERRITIN|x", "FERRITIN", "450", None, "ng/mL",
                               {"role": "INSTANT", "observed_at": "2026-10-01T08:00:00+08:00"},
                               "TABLE", "TABLE:x#row1", "CLINICAL_LAB")
        with self.assertRaises(H1Error) as cm:
            demo.save([lab])
        self.assertEqual(cm.exception.code, "NON_SYNTHETIC_IN_DEMO")

    def test_append_only_schema_drift_and_single_connect_point(self):
        e = self.env()
        e.save(case_items("C2", 0))
        e.export()
        e.sync()
        statements = [(e.torch, "UPDATE h1_outbox SET payload = 'x'"), (e.torch, "DELETE FROM formal_observation"),
                      (e.torch, "INSERT OR REPLACE INTO h1_outbox (seq, commit_id, observation_id, revision, payload, "
                                "payload_sha256) SELECT seq, commit_id, observation_id, revision, 'x', 'x' "
                                "FROM h1_outbox WHERE seq = 1"),
                      (e.track, "DELETE FROM h1_inbox"), (e.track, "UPDATE run_tp SET level = 'NONE'")]
        for conn, sql in statements:
            with self.assertRaises(sqlite3.DatabaseError, msg=sql) as cm:
                conn.execute(sql)
            self.assertIn("APPEND_ONLY", str(cm.exception))
        e.torch.close()
        with self.assertRaises(H1Error) as cm:
            open_db(e.ctx.startorch_db, TORCH_SCHEMA, TORCH_DDL + "\n-- changed\n", root=e.ctx.root)
        self.assertEqual(cm.exception.code, "DB_SCHEMA_MISMATCH")
        raw = sqlite3.connect(e.ctx.startorch_db)  # an outside tool drops a guard trigger
        raw.execute("DROP TRIGGER h1_outbox_no_update")
        raw.commit()
        raw.close()
        with self.assertRaises(H1Error) as cm:
            open_startorch(e.ctx)
        self.assertEqual(cm.exception.code, "DB_SCHEMA_MISMATCH")
        e.torch = sqlite3.connect(":memory:")  # keep tearDown happy
        for path in REF.glob("*.py"):
            if path.name not in ("sqlite_util.py", "test_reference.py"):
                self.assertNotIn("sqlite3.connect(", path.read_text("utf-8"), path.name)

    def test_aud09_database_path_cannot_escape_instance(self):
        ctx = init_instance(self.root, "demo-link", "DEMO", "Asia/Shanghai", "x", NOW)
        outside = Path(self._tmp.name) / "outside"
        outside.mkdir()
        os.symlink(outside / "evil.db", ctx.startrack_db)
        with self.assertRaises(H1Error) as cm:
            open_startrack(ctx)
        self.assertEqual(cm.exception.code, "PATH_OUTSIDE_INSTANCE")
        self.assertFalse((outside / "evil.db").exists())


class TestRecovery(TempDirTest):
    """AUD-03: an alert decided by a run can never be lost by a crash."""

    def test_crash_before_intent_rolls_back_results(self):
        e = self.env("demo-c10")
        e.save(case_items("C10", 0), batch="a")
        e.export()
        e.sync()
        e.save(case_items("C10", 1), batch="b")
        e.export()
        original = cards._record_alert_intent
        cards._record_alert_intent = lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt())
        try:
            with self.assertRaises(KeyboardInterrupt):
                e.sync()
        finally:
            cards._record_alert_intent = original
        self.assertNotIn("2026-10-04", {t["tp"] for t in e.state()["timepoints"] if t["result"]})
        result = e.sync()  # restart: t2 is still NEW, so it is evaluated and the alert is decided again
        self.assertEqual((result["alert"]["tp"], result["alert"]["level"]), ("2026-10-04", "WATCH"))
        self.assertEqual(len(e.notifier.sent), 1)

    def test_crash_after_intent_is_delivered_on_restart(self):
        e = self.env("demo-c10")
        e.save(case_items("C10", 0), batch="a")
        e.export()
        e.sync()
        e.save(case_items("C10", 1), batch="b")
        e.export()

        class Crash:
            channel = "TEST"

            def send(self, *args):
                raise KeyboardInterrupt  # process dies inside the channel call
        with self.assertRaises(KeyboardInterrupt):
            sync(e.track, e.ctx, e.registry, e.card, now=NOW, notifiers=[Crash()])
        self.assertEqual(e.state()["alerts"][0]["pending_channels"], ["TEST"])
        result = e.sync()  # restart with a working channel
        self.assertEqual([d["outcome"] for d in result["deliveries"]], ["SENT"])
        self.assertEqual(len(e.notifier.sent), 1)
        self.assertEqual(e.state()["alerts"][0]["pending_channels"], [])

    def test_result_digest_and_fsync_are_real(self):
        e = self.env("demo-c2")
        calls = []
        original = os.fsync
        os.fsync = lambda fd: (calls.append(fd), original(fd))[1]
        try:
            e.save(case_items("C2", 0))
            e.export()
        finally:
            os.fsync = original
        self.assertGreaterEqual(len(calls), 4)  # data file, manifest file, and their directory each time
        e.sync()
        for result, digest in e.track.execute("SELECT result, result_sha256 FROM run_tp"):
            self.assertEqual(digest, sha256_hex(result.encode()))


# =============================================================================== rules

def vals(**spec) -> dict:
    """vals(FERRITIN="4200", PLT=("150",), FEVER=True) -> {code: Value}; ('>', '2000') for comparators."""
    units = {c: d.unit_canonical for c, d in registry().current.codes.items()}
    out = {}
    for code, v in spec.items():
        if isinstance(v, bool):
            out[code] = Value(code, "BOOLEAN", v, None, None, False, (f"{code}@1",))
        elif isinstance(v, tuple):
            out[code] = Value(code, "DECIMAL", Decimal(v[1]), v[0], units[code], False, (f"{code}@1",))
        else:
            out[code] = Value(code, "DECIMAL", Decimal(v), None, units[code], False, (f"{code}@1",))
    return out


class TestRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pack = RulePack(RULEPACK, registry())

    def rule(self, rid, values):
        return eval_rule(rid, self.pack.rules[rid], values)

    def test_kleene(self):
        self.assertIs(tri_and([True, None]), None)
        self.assertIs(tri_and([False, None]), False)
        self.assertIs(tri_or([False, None]), None)
        self.assertIs(tri_or([True, None]), True)
        self.assertIs(k_of_n([True, True, None], 2), True)
        self.assertIs(k_of_n([True, False, None], 2), None)
        self.assertIs(k_of_n([True, False, False], 2), False)

    def test_interval_compare(self):
        d = Decimal
        table = [((d("2000"), ">"), ">", d("684"), True), ((d("500"), "<"), ">", d("684"), False),
                 ((d("500"), ">"), ">", d("684"), None), ((d("684"), ">="), ">", d("684"), None),
                 ((d("684"), ">"), ">", d("684"), True), ((d("181"), "<="), "<=", d("181"), True),
                 ((d("181"), "<="), "<", d("181"), None), ((d("181"), None), "<", d("181"), False),
                 ((d("181"), None), "<=", d("181"), True), ((d("3"), "<"), ">=", d("3"), False)]
        for (value, comparator), op, threshold, expected in table:
            self.assertIs(compare(value, comparator, op, threshold), expected, (value, comparator, op, threshold))

    def test_thresholds_registered_in_source_units(self):
        tg_or_fib = self.pack.rules["R2"]["criteria"][3]["any"]
        self.assertEqual((tg_or_fib[0]["threshold"], tg_or_fib[1]["threshold"]), (Decimal("265.7100"), Decimal("150.0")))

    def test_c6b_conversion_boundary(self):
        base = dict(FERRITIN="900", PLT="300", AST="40", FIB="400", FEVER=True, SJIA_KNOWN_OR_SUSPECTED=True,
                    LAB_NOT_OTHERWISE_EXPLAINED=True)
        below = apply_rule("SCALE:88.57", Decimal("1.76"))
        above = apply_rule("SCALE:88.57", Decimal("1.77"))
        r_below = self.rule("R1", vals(**base, TG=str(below)))
        r_above = self.rule("R1", vals(**base, TG=str(above)))
        self.assertEqual(r_below["additional"][2]["outcome"], "FALSE")
        self.assertEqual(r_above["additional"][2]["outcome"], "TRUE")

    def test_c9_hlh(self):
        v = vals(FERRITIN="4200", PLT="150", TG="180", FIB="300", HB="85", ANC="2.0", FEVER=True, SPLENOMEGALY=True)
        r2 = self.rule("R2", v)
        self.assertEqual((r2["result"], r2["met_count"], r2["unknown_count"]), ("INDETERMINATE", 3, 3))

    def test_ac_05_coefficient_unit_guard(self):
        bad = strict_loads(canonical_json(RULEPACK))
        bad["rules"]["R3"]["terms"][5]["unit"] = "g/L"
        with self.assertRaises(H1Error) as cm:
            RulePack(bad, registry())
        self.assertEqual(cm.exception.code, "COEFFICIENT_UNIT_MISMATCH")
        v = vals(PLT="150", LDH="950", FERRITIN="4200", CNS_INVOLVEMENT=False, HEMORRHAGE=False, ARTHRITIS=True,
                 SJIA_KNOWN_OR_SUSPECTED=True)
        v["FIB"] = Value("FIB", "DECIMAL", Decimal("3.0"), None, "g/L", False, ("FIB@1",))
        with self.assertRaises(H1Error) as cm:
            self.rule("R3", v)
        self.assertEqual(cm.exception.code, "COEFFICIENT_UNIT_MISMATCH")

    def test_copy_guard_on_rule_names(self):
        bad = strict_loads(canonical_json(RULEPACK))
        bad["rules"]["R2"]["short_zh"] = "HLH-2004 诊断"
        with self.assertRaises(H1Error) as cm:
            RulePack(bad, registry())
        self.assertEqual(cm.exception.code, "RULEPACK_COPY_UNSAFE")

    def test_dynamic_edge_cases(self):
        reg = registry()
        doc = strict_loads(canonical_json(DYNAMIC))
        doc["indicators"] = [
            {"code": "FERRITIN", "role": "CORE", "bad_direction": "UP", "basis": {"kind": "WINDOW_EXTREME", "days": 7},
             "measure": "PCT", "threshold": "0.5", "weight": "1"},
            {"code": "PLT", "role": "CORE", "bad_direction": "DOWN", "basis": {"kind": "PREVIOUS"},
             "measure": "PCT", "threshold": None, "weight": "1"},
            {"code": "AST", "role": "GENERAL", "bad_direction": "UP", "basis": {"kind": "PREVIOUS"},
             "measure": "PCT", "threshold": "0.5", "weight": "1"},
            {"code": "LDH", "role": "GENERAL", "bad_direction": "UP", "basis": {"kind": "FIRST"},
             "measure": "ABS", "threshold": "100", "weight": "1"}]
        cfg = DynamicConfig(doc, reg, "MEDIUM")

        def v(code, value, comparator=None):
            return vals(**{code: (comparator, value) if comparator else value})[code]
        series = {"FERRITIN": [("2026-09-20", v("FERRITIN", "100")), ("2026-10-01", v("FERRITIN", "300")),
                               ("2026-10-03", v("FERRITIN", "500")), ("2026-10-06", v("FERRITIN", "600"))],
                  "PLT": [("2026-10-03", v("PLT", "200")), ("2026-10-06", v("PLT", "100"))],
                  "AST": [("2026-10-03", v("AST", "0")), ("2026-10-06", v("AST", "60"))],
                  "LDH": [("2026-10-01", v("LDH", "300")), ("2026-10-03", v("LDH", "500", ">")),
                          ("2026-10-06", v("LDH", "420"))]}
        out = {i["code"]: i for i in evaluate_dynamic(cfg, "2026-10-06", series)["indicators"]}
        self.assertEqual((out["FERRITIN"]["status"], out["FERRITIN"]["base_tp"], out["FERRITIN"]["change"]),
                         ("TRIGGERED", "2026-10-01", "+100.00%"))  # min within 7 days, not 2026-09-20
        self.assertEqual(out["PLT"]["reason"], "NO_THRESHOLD")
        self.assertEqual(out["AST"]["reason"], "ZERO_BASELINE")
        self.assertEqual((out["LDH"]["status"], out["LDH"]["change"]), ("TRIGGERED", "+120 U/L"))


# =============================================================================== cards end to end

class TestCards(TempDirTest):
    def check_expected(self, e, expected):
        for date, exp in expected.items():
            result = e.tp(date)["result"]
            got = {"R1": result["rules"]["R1"]["result"], "R2": result["rules"]["R2"]["result"],
                   "R3": result["rules"]["R3"]["result"], "score": result["rules"]["R3"]["score"],
                   "dynamic": result["dynamic"]["level"], "level": result["level"],
                   "R2_met": result["rules"]["R2"]["met_count"], "R2_unknown": result["rules"]["R2"]["unknown_count"]}
            for key, value in exp.items():
                if key == "canonical":
                    for code, canon in value.items():
                        self.assertEqual(result["values"][code]["value"], canon, (date, code))
                else:
                    self.assertEqual(got[key], value, (date, key))

    def test_all_synthetic_cases_match_expected(self):
        for case_id, case in CASES["cases"].items():
            with self.subTest(case=case_id):
                e = self.env("demo-" + case_id.lower())
                e.save_case(case_id)
                self.check_expected(e, case["expected"])

    def test_ac_07_c2_alert_once_with_wording(self):
        e = self.env("demo-c2")
        e.save(case_items("C2", 0), batch="t1")
        e.export()
        self.assertIsNone(e.sync()["alert"])
        e.save(case_items("C2", 1), batch="t2")
        e.export()
        alert = e.sync()["alert"]
        self.assertEqual((alert["tp"], alert["level"]), ("2026-10-04", "ALERT"))
        self.assertIn("铁蛋白上升", alert["body"])
        self.assertIn("血小板计数下降", alert["body"])
        self.assertTrue(alert["body"].endswith(ALERT_SUFFIX))
        e.save(case_items("C2", 2), batch="t3")
        e.export()
        self.assertIsNone(e.sync()["alert"])
        self.assertIsNone(e.sync()["alert"])
        self.assertEqual(len(e.notifier.sent), 1)
        self.assertEqual(e.state()["banner"]["tp"], "2026-10-04")

    def test_c7_correction_stale_then_explicit_recompute(self):
        e = self.env("demo-c2")
        e.save_case("C2")
        fix = CASES["corrections"]["C7"]
        e.save([syn(fix["code"], fix["value"][0], fix["value"][1], fix["at"], ref="SYN:C7")], batch="c7")
        e.export()
        result = e.sync()  # PTDS-local DC-15: the corrected time point is re-evaluated automatically
        self.assertEqual((result["updated"], result["stale"]), (fix["expected"]["stale"], []))
        self.assertFalse(e.state()["current"]["stale"])
        self.assertIsNone(result["alert"])
        old = e.track.execute("SELECT result FROM run_tp WHERE tp_date = '2026-10-06' ORDER BY run_id").fetchone()[0]
        self.assertEqual(strict_loads(old)["rules"]["R1"]["result"], "MET")  # old result kept
        self.assertEqual(e.track.execute("SELECT trigger FROM run ORDER BY run_id DESC LIMIT 1").fetchone()[0],
                         "AUTO_UPDATE")
        self.check_expected(e, {"2026-10-06": fix["expected"]["after_recompute"]})
        self.assertEqual(e.track.execute("SELECT count(*) FROM run_tp WHERE tp_date = '2026-10-06'").fetchone()[0], 2)
        self.assertEqual(len(e.notifier.sent), 1)

    def test_history_correction_marks_later_tps_stale(self):
        e = self.env("demo-c2")
        e.save_case("C2")
        e.save([syn("PLT", "300", "×10^9/L", "2026-10-01T08:00:00+08:00", ref="SYN:fix")], batch="fix")
        e.export()
        result = e.sync()
        self.assertEqual((result["updated"], result["stale"]), (["2026-10-01", "2026-10-04", "2026-10-06"], []))

    def test_c10_watch_alert(self):
        e = self.env("demo-c10")
        e.save_case("C10")
        self.assertEqual([(a["tp"], a["level"]) for a in e.state()["alerts"]], [("2026-10-04", "WATCH")])

    def test_correction_raising_latest_level_alerts_once(self):
        e = self.env("demo-c10")
        e.save_case("C10")  # t2 WATCH, alerted once
        e.save([syn("FERRITIN", "900", "ng/mL", "2026-10-04T08:00:00+08:00", ref="SYN:fix")], batch="fix")
        e.export()
        alert = e.sync()["alert"]  # t2 re-evaluated automatically and its level rises
        self.assertEqual((alert["tp"], alert["level"]), ("2026-10-04", "ALERT"))
        self.assertEqual([(a["tp"], a["level"]) for a in e.state()["alerts"]],
                         [("2026-10-04", "WATCH"), ("2026-10-04", "ALERT")])

    def test_ac_09_sensitivity_creates_new_definition(self):
        e = self.env("demo-c2")
        e.save_case("C2")
        old_def = e.card.card_def_id
        set_sensitivity(e.track, e.card.card_id, "HIGH", set_at=NOW)
        e.card = e.load_card(current_sensitivity(e.track, e.card.card_id, "MEDIUM"))
        self.assertNotEqual(old_def, e.card.card_def_id)
        result = e.sync()
        self.assertEqual(result["evaluated"], ["2026-10-01", "2026-10-04", "2026-10-06"])
        self.assertIsNone(result["alert"])
        count = e.track.execute("SELECT count(*) FROM run_tp rt JOIN run r USING (run_id) WHERE r.card_def_id = ?",
                                (old_def,)).fetchone()[0]
        self.assertEqual(count, 3)
        t3 = e.tp("2026-10-06")["result"]["dynamic"]
        self.assertEqual((t3["sensitivity"], t3["multiplier"]), ("HIGH", "0.5"))

    def test_selection_timezone_and_unknown_time(self):
        e = self.env("demo-sel")
        e.save([syn("FERRITIN", "450", "ng/mL", "2026-10-06T08:00:00+08:00"),
                syn("FERRITIN", "900", "ng/mL", "2026-10-06T20:00:00+08:00"),
                syn("TEMP", "38.9", "°C", "2026-10-06T09:00:00+08:00"),
                syn("TEMP", "101.3", "°F", "2026-10-06T21:00:00+08:00"),
                syn("FEVER", "false", None, "2026-10-06T08:00:00+08:00"),
                syn("FEVER", "true", None, "2026-10-06T20:00:00+08:00"),
                syn("AST", "40", "U/L", "2026-10-06T23:30:00+00:00"),
                syn("LDH", "300", "U/L", "x", role="UNKNOWN", ref="SYN:unknown-ldh")])
        e.export()
        e.sync()
        state = e.state()
        self.assertEqual([t["tp"] for t in state["timepoints"]], ["2026-10-06", "2026-10-07"])
        values = e.tp("2026-10-06")["result"]["values"]
        self.assertEqual((values["FERRITIN"]["value"], values["TEMP"]["value"], values["FEVER"]["value"]),
                         ("900", "38.9", "true"))
        self.assertEqual([o["code"] for o in state["unknown_time"]], ["LDH"])
        e2 = self.env("demo-conflict")
        e2.save([syn("FERRITIN", "450", "ng/mL", "2026-10-06T08:00:00+08:00"),
                 syn("FERRITIN", "900", "ng/mL", "2026-10-06", role="DAY")])
        e2.export()
        e2.sync()
        r1 = e2.tp("2026-10-06")["result"]["rules"]["R1"]
        self.assertEqual((r1["required"][0]["conflict"], "FERRITIN" in r1["missing"]), (True, True))

    def test_retraction_vanishes_time_point(self):
        e = self.env("demo-c10")
        e.save_case("C10")
        for (oid,) in e.torch.execute("SELECT DISTINCT observation_id FROM formal_observation").fetchall():
            payload = strict_loads(e.torch.execute(
                "SELECT payload FROM formal_observation WHERE observation_id = ? ORDER BY revision DESC LIMIT 1",
                (oid,)).fetchone()[0])
            if payload["temporal"].get("observed_at", "").startswith("2026-10-04"):
                retract_observation(e.torch, e.ctx, e.registry, oid, batch_id="rx", request_id=f"rx-{oid}",
                                    saved_at=NOW)
        e.export()
        self.assertEqual(e.sync()["updated"], ["2026-10-04"])
        state = e.state()
        self.assertEqual(next(t for t in state["timepoints"] if t["tp"] == "2026-10-04")["status"], "VANISHED")
        self.assertEqual(state["current"]["tp"], "2026-10-01")

    def test_notifier_channels(self):
        argv = MacOSNotifier.argv("PTDS 关注提醒", 'x" & do shell script "rm')
        self.assertEqual(argv[:3], ["osascript", "-e", "on run argv"])
        self.assertEqual(argv[-1], 'x" & do shell script "rm')  # stays data, never AppleScript source

        class Broken:
            channel = "SOMALOOP"

            def send(self, *args):
                raise RuntimeError("bluetooth off")
        e = self.env("demo-c10")
        ok = RecordingNotifier()
        for index in range(2):
            e.save(case_items("C10", index), batch=f"t{index}")
            e.export()
            sync(e.track, e.ctx, e.registry, e.card, now=NOW, notifiers=[Broken(), ok])
        deliveries = e.state()["alerts"][0]["deliveries"]
        self.assertEqual([(d["channel"], d["outcome"]) for d in deliveries], [("SOMALOOP", "FAILED"), ("TEST", "SENT")])
        self.assertEqual(len(ok.sent), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
