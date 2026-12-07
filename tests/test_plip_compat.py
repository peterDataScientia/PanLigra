import sys
import types
import unittest
from unittest.mock import patch
import warnings
from plip_compat import ensure_inchikey_support

class InChIKeyTest(unittest.TestCase):
    def test_native_fallback_and_missing_key(self):
        valid = "ABCDEFGHIJKLMN-ABCDEFGHIJ-A"
        class Molecule:
            def __init__(self, mode):
                self.mode = mode
            def write(self, format="smi", filename=None, overwrite=False, opt=None):
                if format == "inchikey":
                    if self.mode == "native":
                        return valid
                    raise ValueError("Unsupported")
                return self.mode
        chem = types.SimpleNamespace(MolFromSmiles=lambda s: s, inchi=types.SimpleNamespace(MolToInchiKey=lambda m: valid if m == "fallback" else ""))
        modules = {"rdkit": types.SimpleNamespace(Chem=chem), "rdkit.Chem": chem, "openbabel": types.SimpleNamespace(pybel=types.SimpleNamespace(Molecule=Molecule))}
        with patch.dict(sys.modules, modules):
            ensure_inchikey_support()
            ensure_inchikey_support()
            self.assertEqual(Molecule("native").write("inchikey").strip(), valid)
            self.assertEqual(Molecule("fallback").write("inchikey").strip(), valid)
            with self.assertWarns(RuntimeWarning):
                self.assertEqual(Molecule("metal").write("inchikey"), "")
            self.assertEqual(Molecule("metal").write("can"), "metal")

if __name__ == "__main__":
    unittest.main()
