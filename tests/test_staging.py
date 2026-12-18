# tests/test_staging.py
"""
Unit tests for staging config validation and regression checks.
Importable without installed wheel via source checkout.
No network, no secrets, no wheel required for config tests.
"""
from __future__ import annotations

import copy
import unittest

from tools.check_staging import validate_config, load_config, _CONFIG_PATH


VALID_CONFIG = {
    "staging": {
        "description": "Urban MCP local loopback HTTPS staging rehearsal",
        "version": "1.0",
    },
    "tls": {
        "floor_version": "TLSv1.2",
        "cert_ref": "ephemeral:cert",
        "key_ref": "ephemeral:key",
    },
    "server": {
        "bind": "127.0.0.1",
        "port": 0,
        "path": "/mcp",
        "backlog": 32,
        "limit": 16384,
    },
    "grants": {
        "source": "in-memory",
    },
}


class TestValidConfigAccepted(unittest.TestCase):
    def test_valid_config_passes(self):
        validate_config(copy.deepcopy(VALID_CONFIG))

    def test_loaded_toml_validates(self):
        cfg = load_config(_CONFIG_PATH)
        validate_config(cfg)


class TestExtraKeysRejected(unittest.TestCase):
    def test_extra_top_key(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["unexpected"] = "value"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_extra_staging_key(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["staging"]["extra"] = "x"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_extra_tls_key(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["tls"]["extra"] = "x"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_extra_server_key(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["extra"] = "x"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_extra_grants_key(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["grants"]["extra"] = "x"
        with self.assertRaises(ValueError):
            validate_config(cfg)


class TestMissingKeysRejected(unittest.TestCase):
    def test_missing_tls(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        del cfg["tls"]
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_missing_server_bind(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        del cfg["server"]["bind"]
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_missing_grants_source(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        del cfg["grants"]["source"]
        with self.assertRaises(ValueError):
            validate_config(cfg)


class TestWrongValuesRejected(unittest.TestCase):
    def test_wrong_bind(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["bind"] = "0.0.0.0"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_nonzero_port(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["port"] = 8443
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_wrong_path(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["path"] = "/other"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_wrong_tls_floor(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["tls"]["floor_version"] = "TLSv1.1"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_wrong_cert_ref(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["tls"]["cert_ref"] = "/tmp/cert.pem"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_wrong_grants_source(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["grants"]["source"] = "redis"
        with self.assertRaises(ValueError):
            validate_config(cfg)


class TestTypeConfusionRejected(unittest.TestCase):
    def test_port_false_rejected(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["port"] = False
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_port_string_rejected(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["port"] = "0"
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_bind_int_rejected(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"]["bind"] = 127
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_server_not_table(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["server"] = "127.0.0.1"
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_tls_floor_int(self):
        cfg = copy.deepcopy(VALID_CONFIG)
        cfg["tls"]["floor_version"] = 12
        with self.assertRaises(TypeError):
            validate_config(cfg)


class TestValidateConfigExtended(unittest.TestCase):

    def _good(self):
        return copy.deepcopy(VALID_CONFIG)

    def test_server_limit_wrong_value(self):
        cfg = self._good()
        cfg["server"]["limit"] = 999
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_server_limit_wrong_type(self):
        cfg = self._good()
        cfg["server"]["limit"] = "16384"
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_server_backlog_wrong_value(self):
        cfg = self._good()
        cfg["server"]["backlog"] = 64
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_server_backlog_wrong_type(self):
        cfg = self._good()
        cfg["server"]["backlog"] = 32.0
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_staging_version_wrong(self):
        cfg = self._good()
        cfg["staging"]["version"] = "2.0"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_staging_description_wrong(self):
        cfg = self._good()
        cfg["staging"]["description"] = "wrong"
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_staging_description_missing(self):
        cfg = self._good()
        del cfg["staging"]["description"]
        with self.assertRaises(ValueError):
            validate_config(cfg)

    def test_server_port_bool_rejected(self):
        cfg = self._good()
        cfg["server"]["port"] = False
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_server_limit_bool_rejected(self):
        cfg = self._good()
        cfg["server"]["limit"] = True
        with self.assertRaises(TypeError):
            validate_config(cfg)

    def test_server_backlog_bool_rejected(self):
        cfg = self._good()
        cfg["server"]["backlog"] = True
        with self.assertRaises(TypeError):
            validate_config(cfg)


if __name__ == "__main__":
    unittest.main()
