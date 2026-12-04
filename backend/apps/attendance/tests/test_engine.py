"""Noyaux purs du pointage : fuseaux, garde anti-biométrie, calcul de présence, connecteurs, garde SSRF. Sans base de données."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from apps.attendance.connectors import registry
from apps.attendance.connectors.base import MAX_EVENTS_PER_BATCH, MalformedPayload
from apps.attendance.connectors.generic_json import GenericJsonConnector
from apps.attendance.connectors.http_pull import GenericHttpPullConnector
from apps.attendance.connectors.ssrf import TargetNotAllowed, validate_target_url
from apps.attendance.engine import presence as pres
from apps.attendance.engine import sanitizer
from apps.attendance.engine.timezones import InvalidTimestamp, parse_timestamp, work_date

UTC = timezone.utc
MG, FR = "Indian/Antananarivo", "Europe/Paris"


# ------------------------------------------------------------------------------------------ Fuseaux

class TestTimezones:
    def test_local_time_is_converted_to_utc_using_the_device_zone(self):
        instant, flags = parse_timestamp("2026-03-02T08:00:00", "local", MG)  # Madagascar = UTC+3, pas d'heure d'été
        assert instant == datetime(2026, 3, 2, 5, 0, tzinfo=UTC) and flags == ()

    def test_explicit_offset_and_epoch_are_absolute_and_ignore_the_basis(self):
        assert parse_timestamp("2026-03-02T08:00:00+03:00", "local", FR)[0] == datetime(2026, 3, 2, 5, 0, tzinfo=UTC)
        assert parse_timestamp("1772427600", "local", FR)[0] == parse_timestamp("1772427600000", "utc", MG)[0]  # s et ms

    def test_naive_utc_basis_is_flagged_as_assumed(self):
        instant, flags = parse_timestamp("2026-03-02T05:00:00", "utc", MG)
        assert instant == datetime(2026, 3, 2, 5, 0, tzinfo=UTC) and flags == ("assumed_utc",)

    def test_nonexistent_local_time_at_spring_forward_is_flagged(self):
        # Paris 2026-03-29 : 02:00 -> 03:00, donc 02:30 n'existe pas.
        instant, flags = parse_timestamp("2026-03-29T02:30:00", "local", FR)
        assert flags == ("nonexistent_local_time",) and instant.astimezone(ZoneInfo(FR)).hour == 3

    def test_ambiguous_local_time_at_fall_back_takes_first_occurrence_and_is_flagged(self):
        # Paris 2026-10-25 : 03:00 -> 02:00, donc 02:30 existe deux fois ; règle : la première (heure d'été, UTC+2).
        instant, flags = parse_timestamp("2026-10-25T02:30:00", "local", FR)
        assert flags == ("ambiguous_local_time",) and instant == datetime(2026, 10, 25, 0, 30, tzinfo=UTC)

    def test_same_wall_clock_gives_different_utc_across_dst(self):
        winter, _ = parse_timestamp("2026-01-15T08:00:00", "local", FR)
        summer, _ = parse_timestamp("2026-07-15T08:00:00", "local", FR)
        assert (winter.hour, summer.hour) == (7, 6)

    @pytest.mark.parametrize("raw,basis,tz", [
        ("", "utc", MG), (None, "utc", MG), ("pas-une-date", "utc", MG), ("2026-13-45T00:00:00", "utc", MG),
        ("1999-01-01T00:00:00Z", "utc", MG), ("2101-01-01T00:00:00Z", "utc", MG), ("2026-03-02T08:00:00", "weird", MG),
        ("2026-03-02T08:00:00", "local", "Mars/Olympus"), (True, "utc", MG),
    ])
    def test_invalid_input_is_rejected(self, raw, basis, tz):
        with pytest.raises(InvalidTimestamp):
            parse_timestamp(raw, basis, tz)

    def test_work_date_uses_local_time_and_cutoff(self):
        late_evening_utc = datetime(2026, 3, 2, 22, 30, tzinfo=UTC)  # 01:30 le 3 à Madagascar
        assert work_date(late_evening_utc, MG).isoformat() == "2026-03-03"
        assert work_date(late_evening_utc, MG, time(12, 0)).isoformat() == "2026-03-02"  # coupure de midi : poste de nuit


# ------------------------------------------------------------------------------------------ Anti-biométrie

class TestSanitizer:
    def test_clean_payload_passes(self):
        payload = {"events": [{"user_id": "1", "timestamp": "2026-03-02T08:00:00", "method": "fingerprint", "direction": "in"}]}
        assert sanitizer.find_violations(payload) == []  # « fingerprint » comme VALEUR de « method » est un libellé légitime

    @pytest.mark.parametrize("key", [
        "template", "fingerprint_template", "face_image", "photo", "image", "jpeg", "biometric_data", "embedding",
        "minutiae", "iris_code", "enrollData", "palm_vein", "fingerprint", "face", "raw_data", "blob", "featureVector",
    ])
    def test_forbidden_field_names_are_detected_at_any_depth(self, key):
        found = sanitizer.find_violations({"events": [{"user_id": "1", "nested": {key: "x"}}]})
        assert found and key.lower()[:6] in found[0].lower()

    def test_oversized_values_and_binary_are_detected_whatever_the_field_name(self):
        assert sanitizer.find_violations({"events": [{"user_id": "1", "note": "A" * 300}]})
        assert sanitizer.find_violations({"events": [{"user_id": "1", "note": b"\x00\x01"}]})

    def test_only_field_names_are_reported_never_values(self):
        secret = "VALEUR-SECRETE-" + "Z" * 50
        found = sanitizer.find_violations({"template": secret})
        assert found == ["template"] and secret not in str(found)

    def test_excessive_depth_is_flagged(self):
        deep = cur = {}
        for _ in range(12):
            cur["a"] = {}
            cur = cur["a"]
        assert sanitizer.find_violations(deep)


# ------------------------------------------------------------------------------------------ Calcul de présence

def at(h, m=0, s=0, day=2):
    return datetime(2026, 3, day, h, m, s, tzinfo=UTC)


PARAMS = pres.Params(min_gap_seconds=60, max_shift_seconds=16 * 3600, infer_direction=True)


def punches(*items):
    return [pres.Punch(i + 1, t, d) for i, (t, d) in enumerate(items)]


class TestPresence:
    def test_normal_day_with_lunch_break(self):
        r = pres.compute_day(punches((at(8), "in"), (at(12), "out"), (at(13), "in"), (at(17, 30), "out")), PARAMS)
        assert r.worked_seconds == 8.5 * 3600 and r.complete and (r.first_in, r.last_out) == (at(8), at(17, 30))
        assert len(r.intervals) == 2 and r.findings == ()

    def test_missing_out_is_flagged_and_never_guessed(self):
        r = pres.compute_day(punches((at(8), "in")), PARAMS)
        assert r.worked_seconds == 0 and not r.complete and [f.kind for f in r.findings] == ["missing_out"]

    def test_orphan_out_and_double_in(self):
        assert [f.kind for f in pres.compute_day(punches((at(17), "out")), PARAMS).findings] == ["orphan_out"]
        r = pres.compute_day(punches((at(8), "in"), (at(9), "in"), (at(17), "out")), PARAMS)
        assert [f.kind for f in r.findings] == ["double_in"] and r.worked_seconds == 9 * 3600  # on garde la plus ancienne

    def test_double_tap_is_ignored_as_a_bounce(self):
        r = pres.compute_day(punches((at(8, 0, 0), "in"), (at(8, 0, 20), "in"), (at(17), "out")), PARAMS)
        assert r.ignored_event_ids == (2,) and r.findings == () and r.complete

    def test_unknown_direction_alternates_when_inference_is_on_and_is_marked(self):
        r = pres.compute_day(punches((at(8), "unknown"), (at(12), "unknown"), (at(13), "unknown"), (at(17), "unknown")), PARAMS)
        assert r.worked_seconds == 8 * 3600 and all(i.inferred for i in r.intervals) and r.complete

    def test_unknown_direction_is_flagged_when_inference_is_off(self):
        r = pres.compute_day(punches((at(8), "unknown")), pres.Params(60, 99999, False))
        assert [f.kind for f in r.findings] == ["unknown_direction"] and not r.complete

    def test_long_shift_is_flagged_but_still_counted(self):
        r = pres.compute_day(punches((at(0, 1), "in"), (at(23, 59), "out")), pres.Params(60, 16 * 3600, True))
        assert [f.kind for f in r.findings] == ["long_shift"] and r.worked_seconds > 16 * 3600 and r.complete

    def test_order_of_arrival_does_not_matter(self):
        events = [(at(17), "out"), (at(8), "in"), (at(12), "out"), (at(13), "in")]
        a, b = pres.compute_day(punches(*events), PARAMS), pres.compute_day(punches(*sorted(events)), PARAMS)
        assert a.worked_seconds == b.worked_seconds == 8 * 3600

    def test_empty_day(self):
        r = pres.compute_day([], PARAMS)
        assert r.worked_seconds == 0 and not r.complete and r.first_in is None

    def test_result_is_deterministic(self):
        events = punches((at(8), "in"), (at(9), "in"), (at(17), "out"), (at(18), "out"))
        assert pres.compute_day(events, PARAMS) == pres.compute_day(list(reversed(events)), PARAMS)


# ------------------------------------------------------------------------------------------ Connecteurs

class TestConnectors:
    def test_registry_lists_shipped_connectors_and_rejects_unknown(self):
        vendors = {c.vendor for c in registry.available()}
        assert {"generic_json", "generic_http_pull"} <= vendors
        assert registry.supports("generic_json", "n'importe quel modèle") and not registry.supports("inconnu", "x")
        with pytest.raises(KeyError):
            registry.get("inconnu")

    def test_registry_refuses_invalid_ids_and_conflicting_registrations(self):
        class Bad(GenericJsonConnector):
            vendor = "Bad Vendor!"

        with pytest.raises(ValueError):
            registry.register(Bad())

        class Clash(GenericJsonConnector):
            vendor = "generic_json"

        with pytest.raises(ValueError):
            registry.register(Clash())

    def test_generic_json_parses_and_normalises(self):
        batch = GenericJsonConnector().parse({
            "time_basis": "local", "device_now": "2026-03-02T08:00:05",
            "events": [{"user_id": 42, "timestamp": "2026-03-02T08:00:00", "direction": "in", "method": "card", "event_id": 7, "extra": "ignoré"}],
        })
        punch = batch.punches[0]
        assert (punch.terminal_user_id, punch.direction, punch.method, punch.device_event_id) == ("42", "in", "card", "7")
        assert batch.time_basis == "local" and batch.device_now == "2026-03-02T08:00:05" and not batch.invalid

    def test_invalid_items_are_reported_individually_without_losing_the_good_ones(self):
        batch = GenericJsonConnector().parse({"events": [
            {"user_id": "1", "timestamp": "2026-03-02T08:00:00"}, "pas un objet", {"timestamp": "x"}, {"user_id": "2"},
            {"user_id": "3", "timestamp": "t", "direction": "sideways"}, {"user_id": "4", "timestamp": "t", "method": "telepathy"},
            {"user_id": "x" * 65, "timestamp": "t"},
        ]})
        assert len(batch.punches) == 1
        assert dict(batch.invalid) == {1: "not_an_object", 2: "user_id_missing", 3: "timestamp_missing", 4: "direction_invalid",
                                       5: "method_invalid", 6: "user_id_too_long"}

    @pytest.mark.parametrize("payload", [[], "x", {"events": "x"}, {"events": [], "time_basis": "mars"}, {"events": [{}] * (MAX_EVENTS_PER_BATCH + 1)}])
    def test_malformed_payloads_raise(self, payload):
        with pytest.raises(MalformedPayload):
            GenericJsonConnector().parse(payload)

    def test_pull_connector_fetches_through_the_injected_transport_and_advances_the_cursor(self):
        calls = []

        def http(url, headers, timeout):
            calls.append((url, headers))
            return 200, b'{"events": [{"user_id": "1", "timestamp": "2026-03-02T08:00:00"}], "next_cursor": "c2"}'

        result = GenericHttpPullConnector().fetch({"base_url": "http://10.0.0.5/api/"}, "tok", {"since": "c1"}, http)
        assert calls[0][0] == "http://10.0.0.5/api/punches?since=c1" and calls[0][1]["Authorization"] == "Bearer tok"
        assert result.next_cursor == {"since": "c2"}

    def test_pull_connector_errors_never_leak_the_response_body(self):
        from apps.attendance.connectors.base import ConnectorError

        with pytest.raises(ConnectorError) as err:
            GenericHttpPullConnector().fetch({"base_url": "http://x"}, None, None, lambda *a: (500, b"DONNEE-PERSONNELLE"))
        assert "DONNEE-PERSONNELLE" not in str(err.value)

    def test_connector_config_is_validated(self):
        assert GenericHttpPullConnector().validate_config({"base_url": "ftp://x"})
        assert GenericHttpPullConnector().validate_config({"base_url": "http://x", "password": "p"})  # clé inconnue refusée
        assert not GenericHttpPullConnector().validate_config({"base_url": "https://x"})
        assert GenericJsonConnector().validate_config({"secret": "x"})


# ------------------------------------------------------------------------------------------ SSRF

class TestSsrfGuard:
    ALLOWED = ["10.20.0.0/16"]

    def test_allowed_private_target_passes(self):
        assert validate_target_url("http://10.20.3.4:8080/x", self.ALLOWED) == ["10.20.3.4"]

    def test_disabled_by_default(self):
        with pytest.raises(TargetNotAllowed, match="désactivée"):
            validate_target_url("http://10.20.3.4/", [])

    @pytest.mark.parametrize("url", [
        "http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/meta-data/", "http://[::1]/",
        "http://0.0.0.0/", "http://10.21.0.1/", "http://8.8.8.8/", "ftp://10.20.0.1/", "file:///etc/passwd",
        "http://user:pass@10.20.0.1/", "http:///nohost", "gopher://10.20.0.1/",
    ])
    def test_dangerous_targets_are_refused(self, url):
        with pytest.raises(TargetNotAllowed):
            validate_target_url(url, ["10.20.0.0/16", "0.0.0.0/0"] if "127" in url or "169" in url or "::1" in url or "0.0.0.0" in url else self.ALLOWED)

    def test_loopback_and_metadata_stay_denied_even_when_the_allowed_range_contains_them(self):
        for url in ("http://127.0.0.1/", "http://169.254.169.254/"):
            with pytest.raises(TargetNotAllowed, match="interdite"):
                validate_target_url(url, ["0.0.0.0/0"])
