"""Dependency-light batch PDBQT contract tests (conversion/PLIP mocked)."""
import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import batch_studio as batch
import pdbqt_preparation as prep


def pdb_atom(serial, residue="ALA", chain="A", resnum=1):
    return (f"ATOM  {serial:5d}  C   {residue:>3} {chain}{resnum:4d}    "
            "   1.000   2.000   3.000  1.00  0.00           C  ")


class BatchDockingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rec = self.root / "rec.pdb"
        self.rec.write_text(pdb_atom(100) + "\nEND\n")
        self.lig = self.root / "lig.pdbqt"
        self.lig.write_text("MODEL 1\nREMARK VINA RESULT: -7.1 0 0\nENDMDL\n"
                            "MODEL 2\nREMARK VINA RESULT: -6.2 0 0\nENDMDL\n")

    def test_pose_scores_and_incomplete_models(self):
        self.assertEqual(prep._pose_scores(self.lig), [-7.1, -6.2])
        self.lig.write_text("MODEL 1\n")
        with self.assertRaisesRegex(ValueError, "Incomplete"):
            prep._extract_pdbqt_models(self.lig)

    def test_shared_smiles_remark(self):
        self.lig.write_text("REMARK SMILES C\nMODEL 1\nENDMDL\nMODEL 2\nREMARK SMILES CC\nENDMDL\n")
        first, second = prep._extract_pdbqt_models(self.lig)
        self.assertIn("REMARK SMILES C\n", first)
        self.assertNotIn("REMARK SMILES C\n", second)
        self.assertIn("REMARK SMILES CC", second)

    def test_pose_conversion_preserves_serials_and_connectivity(self):
        def convert(source, output, fmt, selected_block=None):
            self.assertIn("-6.2", selected_block)
            Path(output).write_text(pdb_atom(1) + "\n" + pdb_atom(2) + "\nCONECT    1    2\nEND\n")
        with patch.object(prep, "_convert_with_obabel", side_effect=convert):
            combined, count = prep._build_pdbqt_complex(self.rec, self.lig, self.root, 1)
        contents = combined.read_text()
        self.assertEqual(count, 2)
        self.assertIn("HETATM  101", contents)
        self.assertIn("CONECT  101  102", contents)

    def test_selected_pose_charge_and_provenance(self):
        with patch.object(prep, "_build_pdbqt_complex", return_value=(self.rec, 2)) as convert:
            with patch.object(batch, "analyze_complex", return_value={"site":"LIG:Z:900"}) as analyze:
                scene, provenance = batch.analyze_item({"id":"x","receptor":self.rec,"ligand":self.lig,"pose":2,"formal_charge":-1})
        self.assertEqual(convert.call_args.kwargs["pose_index"], 1)
        analyze.assert_called_once_with(self.rec, "LIG:Z:900", ligand_formal_charge=-1)
        self.assertEqual(provenance["pose_score_kcal_mol"], -6.2)
        self.assertEqual(provenance["formal_charge"], -1)
        self.assertEqual(len(provenance["ligand"]["sha256"]), 64)

    def test_missing_charge_and_invalid_pose(self):
        item = {"id":"x","receptor":self.rec,"ligand":self.lig}
        with patch.object(prep, "_pdbqt_pose_formal_charge", return_value=None):
            with self.assertRaisesRegex(ValueError, "formal_charge"):
                batch.analyze_item(item)
        with self.assertRaisesRegex(ValueError, "outside"):
            batch.analyze_item(dict(item, pose=3, formal_charge=0))

    def test_manifest_resolves_relative_paths_and_blank_columns(self):
        manifest = self.root / "inputs.csv"
        manifest.write_text("id,path,site,receptor,ligand,pose,formal_charge\np,rec.pdb,,,,,\nd,,,rec.pdb,lig.pdbqt,2,0\n")
        a,b = batch.manifest_items(manifest)
        self.assertEqual(a["path"], self.rec)
        self.assertIsNone(a["receptor"])
        self.assertIsNone(b["path"])
        self.assertEqual(b["ligand"], self.lig)
        self.assertEqual(b["pose"], "2")

    def test_partial_failure_keeps_success_and_provenance(self):
        target = self.root / "batch.html"
        with patch.object(batch, "analyze_item", side_effect=[({"site":"S"}, {"mode":"pdb"}), ValueError("bad")]):
            with patch.object(batch, "export_html") as export:
                failures = batch.batch([{"id":"ok"},{"id":"bad","ligand":self.lig}],target)
        self.assertEqual(failures[0]["id"], "bad")
        self.assertEqual(export.call_args.args[0][0]["id"], "ok")
        report = json.loads(Path(str(target)+".report.json").read_text())
        self.assertEqual(report["successful"], ["ok"])
        self.assertEqual(report["inputs"][0]["mode"], "pdb")

    def test_cli_one_shared_receptor(self):
        with patch("sys.argv", ["batch", "--receptor", str(self.rec), "--input", str(self.root), "--pose", "2", "--formal-charge", "0", "--output", str(self.root/"batch.html")]):
            with patch.object(batch, "batch", return_value=[]) as run:
                self.assertEqual(batch.main(), 0)
        items = run.call_args.args[0]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["ligand"], self.lig)
        self.assertEqual(items[0]["pose"], 2)
        self.assertEqual(items[0]["formal_charge"], 0)

    def test_legacy_pdb_input(self):
        with patch.object(batch, "analyze_complex", return_value={"site":"S"}) as analyze:
            _, metadata = batch.analyze_item({"id":"x","path":self.rec})
        analyze.assert_called_once_with(self.rec, None)
        self.assertEqual(metadata["mode"], "pdb")

if __name__ == "__main__":
    unittest.main()
