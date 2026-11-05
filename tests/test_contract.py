import copy
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify import load_contract, validate_contract


class ContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load_contract()

    def validator(self, name):
        return Draft202012Validator({"$ref": f"#/components/schemas/{name}",
                                     "components": self.spec["components"]})

    def test_contract_is_valid(self):
        validate_contract(self.spec)

    def test_numeric_missing_and_null_selection_ids_are_rejected(self):
        validator = self.validator("Selection")
        for selection in ({"id": 123, "marketId": "m"}, {"id": None, "marketId": "m"}, {"id": "s"}):
            self.assertFalse(validator.is_valid(selection))
        self.assertTrue(validator.is_valid({"id": "s", "marketId": "m", "newProviderField": 42}))

    def test_timeline_dictionary_is_distinct_from_metadata_arrays(self):
        from test_timeline import timeline_records
        metadata, prices = [record["body"] for record in timeline_records()]
        self.assertTrue(self.validator("TimelineMetadata").is_valid(metadata))
        self.assertTrue(self.validator("TimelinePrices").is_valid(prices))
        metadata["selections"] = {}
        prices["selections"] = []
        self.assertFalse(self.validator("TimelineMetadata").is_valid(metadata))
        self.assertFalse(self.validator("TimelinePrices").is_valid(prices))

    def test_partial_market_response_does_not_require_events(self):
        validator = self.validator("MarketSnapshot")
        self.assertTrue(validator.is_valid({"markets": [], "selections": []}))
        self.assertFalse(validator.is_valid({"markets": [], "selections": {}}))

    def test_write_operations_are_rejected(self):
        spec = copy.deepcopy(self.spec)
        spec["paths"]["/synthetic"] = {"post": {"responses": {"200": {"description": "Synthetic response"}}}}
        with self.assertRaisesRegex(ValueError, "Only GET"):
            validate_contract(spec)


if __name__ == "__main__":
    unittest.main()
