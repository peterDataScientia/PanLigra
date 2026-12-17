"""Stereochemical regression tests for the shared PanLigra depiction path."""
import unittest
from pathlib import Path

from rdkit import Chem
from rdkit.Chem import AllChem
from ligand_depiction import prepare_ligand_depiction, bond_stereo_kind

CUC7 = "CC(=O)OC(C)(C)/C=C/C(=O)[C@@](C)([C@H]1[C@@H](C[C@@]2([C@@]1(CC(=O)[C@]34[C@H]2C=C[C@]5([C@H]3CC[C@@H](C5(C)C)O)OC4)C)C)O)O"


def canonical(mol):
    return Chem.MolToSmiles(Chem.RemoveHs(mol), isomericSmiles=True)


class StereoDepictionTests(unittest.TestCase):
    def check_pose(self, smiles, expected_centres, polar_h):
        reference = Chem.MolFromSmiles(smiles)
        pose = Chem.AddHs(reference)
        self.assertEqual(AllChem.EmbedMolecule(pose, randomSeed=42), 0)
        expected = canonical(reference)
        coords = pose.GetConformer().GetPositions().copy()
        # Reproduce structure input that has coordinates but no stereo tags.
        Chem.RemoveStereochemistry(pose)
        depiction = prepare_ligand_depiction(pose)
        self.assertEqual(canonical(depiction), expected)
        self.assertEqual(len(Chem.FindMolChiralCenters(depiction)), expected_centres)
        self.assertEqual(sum(a.GetAtomicNum() == 1 for a in depiction.GetAtoms()), polar_h)
        self.assertTrue(all(a.GetIsotope() == 0 for a in depiction.GetAtoms()))
        self.assertFalse(depiction.GetConformer().Is3D())
        self.assertTrue(pose.GetConformer().Is3D())
        self.assertTrue((coords == pose.GetConformer().GetPositions()).all())
        wedge_bonds = [b for b in depiction.GetBonds() if bond_stereo_kind(b)]
        self.assertEqual(len(wedge_bonds), expected_centres)
        for b in wedge_bonds:
            self.assertEqual(b.GetBondType(), Chem.BondType.SINGLE)
            self.assertNotEqual(b.GetBeginAtom().GetChiralTag(), Chem.ChiralType.CHI_UNSPECIFIED)
        # Molfile round-trip independently checks that wedges convey the chirality.
        restored = Chem.MolFromMolBlock(Chem.MolToMolBlock(depiction), removeHs=False)
        self.assertEqual(canonical(restored), expected)

    def test_enantiomers(self):
        self.check_pose("C[C@H](O)F", 1, 1)
        self.check_pose("C[C@@H](O)F", 1, 1)

    def test_achiral(self):
        self.check_pose("CC(O)C", 0, 1)

    def test_cuc7_public_reference(self):
        self.check_pose(CUC7, 10, 3)

    def test_render_paths(self):
        root = Path(__file__).resolve().parents[1]
        engine = (root / "interactive_engine.py").read_text()
        editor = (root / "editor.html").read_text()
        static = (root / "utils.py").read_text()
        self.assertIn('"stereo": bond_stereo_kind(bond)', engine)
        self.assertIn("-float(p.y)", engine)
        self.assertIn("drawMolecularStereo(g,b,a,c,bondColor", editor)
        self.assertIn('bond_type in {"WEDGE", "DASH"}', static)
        self.assertIn("coords.x, -coords.y", static)


if __name__ == "__main__":
    unittest.main()
