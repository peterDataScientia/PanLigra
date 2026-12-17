import math
from types import SimpleNamespace as NS
import unittest

from interaction_quality import neutral_ester_oxygen_pairs, exclude_neutral_ester_salt_bridges, coordinate_quality, annotate_contact_quality, source_graph_quality
from interaction_3d import build_3d_interaction_segments


def pdbline(n, name, res, chain, rid, xyz, el):
    return f"HETATM{n:5d} {name:>4s} {res:3s} {chain}{rid:4d}    {xyz[0]:8.3f}{xyz[1]:8.3f}{xyz[2]:8.3f}  1.00  0.00          {el:>2s}  "


class QualityTests(unittest.TestCase):
    def test_neutral_ester_not_carboxylate(self):
        try:
            from rdkit import Chem
        except ImportError:
            self.skipTest("RDKit unavailable in lightweight test environment")
        mol = Chem.MolFromSmiles("CC(=O)OC")
        for a in mol.GetAtoms():
            a.SetMonomerInfo(Chem.AtomPDBResidueInfo(f"A{a.GetIdx()}"))
        pair = frozenset(("A2", "A3"))
        self.assertEqual(neutral_ester_oxygen_pairs(mol), {pair})
        self.assertEqual(neutral_ester_oxygen_pairs(Chem.MolFromSmiles("CC(=O)[O-]")), set())
        self.assertEqual(neutral_ester_oxygen_pairs(Chem.MolFromSmiles("CC(=O)O")), set())
        names = ["A2","A3","A5"]
        atoms = [NS(OBAtom=NS(GetResidue=lambda name=name: NS(GetAtomID=lambda _a: name))) for name in names]
        bad = NS(negative=NS(atoms_orig_idx=[1,2]), restype="LYS",resnr=2,reschain="A",distance=4.9)
        keep = NS(negative=NS(atoms_orig_idx=[2,3]), restype="LYS",resnr=2,reschain="A",distance=4.9)
        plip = NS(saltbridge_lneg=[bad,keep])
        with self.assertWarns(RuntimeWarning):
            excluded = exclude_neutral_ester_salt_bridges(plip,NS(atoms=atoms),mol)
        self.assertEqual(plip.saltbridge_lneg,[keep])
        self.assertEqual(len(excluded),1)

    def test_all_hbonds_and_anchor_identity(self):
        pdb = "\n".join([pdbline(1,"O1","LIG","Z",900,(0,0,0),"O"),
                          pdbline(2,"O2","LIG","Z",900,(8,0,0),"O")])
        def hb(a,b):
            return NS(d=NS(coords=a),a=NS(coords=b),distance_ad=math.dist(a,b),restype="ASP",resnr=1,reschain="A")
        first,second = hb((0,0,0),(0,3,0)),hb((8,0,0),(8,3,0))
        third = hb((0,0,0),(0,2.91,0))
        plip = NS(hbonds_pdon=[third], all_hbonds_pdon=[second,third,first], all_hbonds_ldon=[])
        rows = [{"id":i,"type":"HB","sourceResidue":"ASP1_A","anchorAtom":name,"originalDistance":dist}
                for i,name,dist in [("a","O1",3.0),("b","O1",2.91),("c","O2",3.0)]]
        out = build_3d_interaction_segments(plip,{"site":"LIG:Z:900","threeDStructure":pdb,"interactions":rows})
        self.assertEqual([r["id"] for r in out],["a","b","c"])
        self.assertEqual(out[0]["start"],[0.,0.,0.])
        self.assertEqual(out[2]["start"],[8.,0.,0.])
        self.assertEqual(out[0]["distance"],3.0)

    def test_short_carbon_contact(self):
        pdb = "\n".join([pdbline(1,"C1","LIG","Z",900,(0,0,0),"C"),
                          pdbline(2,"CB","ALA","A",513,(2.29,0,0),"C"),
                          pdbline(3,"O","ALA","A",513,(2.1,0,0),"O")])
        out = coordinate_quality(pdb,"LIG:Z:900")
        self.assertEqual(len(out["shortCarbonContacts"]),1)
        self.assertEqual(out["shortCarbonContacts"][0]["distance"],2.29)

    def test_exact_clash_mapping(self):
        pdb = "\n".join([pdbline(1,"C1","LIG","Z",900,(0,0,0),"C"),
                          pdbline(2,"CB","ALA","A",513,(2.29,0,0),"C"),
                          pdbline(3,"CA","ALA","A",513,(0,3.6,0),"C"),
                          pdbline(4,"O","ALA","A",513,(2.1,0,0),"O")])
        rows = [{"id":i,"type":"HPI","sourceResidue":"ALA513_A","anchorAtom":"C1"}
                for i in ("short","normal","wrong")]
        segments = [{"id":"short","type":"HPI","start":[2.29,0,0],"end":[0,0,0]},
                    {"id":"normal","type":"HPI","start":[0,3.6,0],"end":[0,0,0]},
                    {"id":"wrong","type":"HPI","start":[0,2.29,0],"end":[0,0,0]}]
        scene = {"site":"LIG:Z:900","threeDStructure":pdb,"interactions":rows,
                 "threeDInteractions":segments,"scientificData":{"qualityAudit":coordinate_quality(pdb,"LIG:Z:900")}}
        q = annotate_contact_quality(scene)
        self.assertEqual(q["potentialStericClashInteractionIds"], ["short"])
        self.assertEqual(q["shortCarbonContacts"][0]["interactionIds"], ["short"])
        self.assertEqual(q["shortCarbonContacts"][0]["vdwOverlapAngstrom"], 1.11)
        self.assertEqual(len(scene["interactions"]), 3)

    def test_source_graph_audit(self):
        try:
            from rdkit import Chem
        except ImportError:
            self.skipTest("RDKit unavailable")
        scene = {"atoms":[{"id":0,"element":"C"},{"id":1,"element":"C"}],
                 "bonds":[{"a":0,"b":1,"order":2}]}
        self.assertEqual(source_graph_quality(scene,"C=C")["status"],"match")
        self.assertEqual(source_graph_quality(scene,"CC")["status"],"mismatch")
        self.assertEqual(source_graph_quality(scene,None)["status"],"unavailable")

if __name__ == "__main__":
    unittest.main()
