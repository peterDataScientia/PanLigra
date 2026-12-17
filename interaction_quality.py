"""Conservative chemical/coordinate checks; never modify docking coordinates."""
from __future__ import annotations

import math
from collections import defaultdict
from itertools import product
import warnings


def neutral_ester_oxygen_pairs(mol):
    """Return named oxygen pairs for neutral C(=O)-O-C groups.

    Do not treat neutral carboxylic acids, charged carboxylates, or arbitrary
    neutral molecules as equivalent to an ester.
    """
    pairs = set()
    for c in mol.GetAtoms():
        if c.GetAtomicNum() != 6 or c.GetFormalCharge() != 0:
            continue
        single, double = [], []
        for bond in c.GetBonds():
            o = bond.GetOtherAtom(c)
            if o.GetAtomicNum() != 8 or o.GetFormalCharge() != 0:
                continue
            order = bond.GetBondTypeAsDouble()
            if order == 2:
                double.append(o)
            elif order == 1 and any(n.GetAtomicNum() == 6 and n.GetIdx() != c.GetIdx()
                                    for n in o.GetNeighbors()):
                single.append(o)
        for a in single:
            for b in double:
                infos = [atom.GetPDBResidueInfo() for atom in (a, b)]
                if all(infos):
                    pairs.add(frozenset(i.GetName().strip() for i in infos))
    return pairs


def exclude_neutral_ester_salt_bridges(interactions, input_pdb, mol):
    """Reject only negative ligand groups proven to be neutral ester O pairs.

    Preserve the excluded record details for audit; other charge groups remain
    untouched. Use the same original-index mapping as the PanLigra renderer.
    """
    pairs = neutral_ester_oxygen_pairs(mol)
    excluded, kept = [], []
    for sb in getattr(interactions, "saltbridge_lneg", []):
        try:
            ids = [int(i) for i in sb.negative.atoms_orig_idx]
            if any(i < 1 or i > len(input_pdb.atoms) for i in ids):
                raise IndexError("Invalid PLIP source index")
            names = []
            for i in ids:
                obatom = input_pdb.atoms[i-1].OBAtom
                names.append(obatom.GetResidue().GetAtomID(obatom).strip())
            if len(names) == 2 and frozenset(names) in pairs:
                excluded.append({"type": "SB", "residue": f"{sb.restype}{sb.resnr}_{sb.reschain}",
                                 "ligandAtoms": names, "distance": float(sb.distance),
                                 "reason": "Neutral ester, not a negatively charged carboxylate"})
                continue
        except (AttributeError, IndexError, TypeError, ValueError):
            pass  # Unresolved identity is not evidence to discard a contact.
        kept.append(sb)
    if excluded:
        interactions.saltbridge_lneg = kept
        warnings.warn(f"Excluded {len(excluded)} neutral-ester salt bridge(s); see quality audit.",
                      RuntimeWarning, stacklevel=2)
    return excluded


def pdb_atoms(pdb):
    for line in pdb.splitlines():
        if not line.startswith(("ATOM  ", "HETATM")):
            continue
        try:
            yield (line[12:16].strip(), line[17:20].strip(), line[21:22],
                   line[22:26].strip(), line[76:78].strip().upper(),
                   tuple(float(line[i:i+8]) for i in (30,38,46)))
        except ValueError:
            continue


def ligand_atom_coordinates(pdb, site):
    parts = site.split(":")
    if len(parts) != 3:
        return {}
    out, ambiguous = {}, set()
    for name, res, chain, number, element, xyz in pdb_atoms(pdb):
        if [res, chain, number] == parts:
            if name in out:
                ambiguous.add(name)
            out[name] = xyz
    return {name: xyz for name, xyz in out.items() if name not in ambiguous}


def coordinate_quality(pdb, site):
    """Flag short carbon-carbon contacts, not all short polar contacts."""
    parts = site.split(":")
    if len(parts) != 3:
        return {}
    grid = defaultdict(list)
    ligand = []
    for name, res, chain, number, element, xyz in pdb_atoms(pdb):
        if element != "C":
            continue
        if [res, chain, number] == parts:
            ligand.append((name, xyz))
        else:
            grid[tuple(math.floor(v / 3) for v in xyz)].append((name, res, chain, number, xyz))
    contacts = []
    for name, xyz in ligand:
        key = tuple(math.floor(v / 3) for v in xyz)
        for offset in product((-1, 0, 1), repeat=3):
            for other, res, chain, number, point in grid[tuple(a+b for a,b in zip(key,offset))]:
                distance = math.dist(xyz,point)
                if distance < 3.0:
                    contacts.append({"ligandAtom":name,"receptorAtom":other,
                                     "residue":f"{res}{number}_{chain}","distance":round(distance,3),
                                     "vdwOverlapAngstrom":round(3.4-distance,3)})
    contacts.sort(key=lambda c: c["distance"])
    return {"shortCarbonContacts":contacts,"shortCarbonContactCutoffAngstrom":3.0,
            "method":"Intermolecular C–C distances < 3.0 Å (nominal carbon radius 1.7 Å; overlap > 0.4 Å).",
            "note":"Potential steric clashes only; not a full all-atom clashscore or energy calculation. Coordinates and PLIP records are unchanged."}


def tetrahedral_geometry(scene, pdb):
    """Signed volumes in named-atom order, for relative pose consistency only.

    This is not an absolute stereochemistry or CIP assignment; equivalent
    substituents may yield non-stereogenic tetrahedral centres.
    """
    coords = ligand_atom_coordinates(pdb, scene.get("site", ""))
    atoms = {a["id"]: a for a in scene.get("atoms", [])}
    bonds = defaultdict(list)
    for b in scene.get("bonds", []):
        bonds[b["a"]].append((b["b"],b["order"]))
        bonds[b["b"]].append((b["a"],b["order"]))
    volumes = {}
    for i, atom in atoms.items():
        if atom.get("element") != "C" or any(order != 1 for _,order in bonds[i]):
            continue
        names = sorted(atoms[j]["name"] for j,_ in bonds[i] if atoms[j]["element"] != "H")
        if len(names) not in (3,4) or any(n not in coords for n in names) or atom["name"] not in coords:
            continue
        origin = coords[atom["name"]] if len(names) == 3 else coords[names[3]]
        a,b,c = [tuple(x-y for x,y in zip(coords[n],origin)) for n in names[:3]]
        det = a[0]*(b[1]*c[2]-b[2]*c[1])-a[1]*(b[0]*c[2]-b[2]*c[0])+a[2]*(b[0]*c[1]-b[1]*c[0])
        volumes[atom["name"]] = round(det,4)
    return volumes


def annotate_contact_quality(scene):
    """Link short C–C pairs to exact mapped PLIP HPI endpoints, read-only.
    
    Unmapped contacts are retained in the audit; never infer a pair from
    residue name and distance alone.
    """
    quality = scene.setdefault("scientificData", {}).setdefault("qualityAudit", {})
    pdb = scene.get("threeDStructure", "")
    site = scene.get("site", "")
    ligand = ligand_atom_coordinates(pdb, site)
    receptor = defaultdict(list)
    for name, res, chain, number, element, xyz in pdb_atoms(pdb):
        if element == "C" and f"{res}:{chain}:{number}" != site:
            receptor[(f"{res}{number}_{chain}", name)].append(xyz)
    segments = {r["id"]: r for r in scene.get("threeDInteractions", []) if r.get("type") == "HPI"}
    records = {r["id"]: r for r in scene.get("interactions", []) if r.get("type") == "HPI"}
    flagged = set()
    for c in quality.get("shortCarbonContacts", []):
        matches = []
        anchor = ligand.get(c["ligandAtom"])
        other = receptor.get((c["residue"], c["receptorAtom"]), [])
        if anchor is not None and len(other) == 1:
            for ident, rec in segments.items():
                row = records.get(ident, {})
                if row.get("anchorAtom") != c["ligandAtom"] or row.get("sourceResidue") != c["residue"]:
                    continue
                a, b = rec["start"], rec["end"]
                if ((math.dist(a, anchor) < 0.015 and math.dist(b, other[0]) < 0.015)
                        or (math.dist(b, anchor) < 0.015 and math.dist(a, other[0]) < 0.015)):
                    matches.append(ident)
        c["interactionIds"] = sorted(matches)
        flagged.update(matches)
    quality["potentialStericClashInteractionIds"] = sorted(flagged)
    return quality


def source_graph_quality(scene, smiles):
    """Audit, not silently replace, the reconstructed graph using source SMILES."""
    if not smiles:
        return {"status": "unavailable", "reason": "No source REMARK SMILES"}
    try:
        from rdkit import Chem
        ref = Chem.MolFromSmiles(smiles)
        if ref is None:
            return {"status": "unavailable", "reason": "Invalid source SMILES"}
        rw = Chem.RWMol()
        ids = {}
        for row in scene["atoms"]:
            atom = Chem.Atom(row["element"])
            atom.SetFormalCharge(int(row.get("formalCharge", 0)))
            ids[row["id"]] = rw.AddAtom(atom)
        orders = {1: Chem.BondType.SINGLE, 2: Chem.BondType.DOUBLE, 3: Chem.BondType.TRIPLE}
        for b in scene["bonds"]:
            i, j = ids[b["a"]], ids[b["b"]]
            if b.get("aromatic"):
                rw.AddBond(i, j, Chem.BondType.AROMATIC)
                rw.GetAtomWithIdx(i).SetIsAromatic(True)
                rw.GetAtomWithIdx(j).SetIsAromatic(True)
            else:
                rw.AddBond(i, j, orders[b["order"]])
        observed = rw.GetMol()
        Chem.SanitizeMol(observed)
        def canonical(m):
            m = Chem.RemoveHs(Chem.Mol(m))
            Chem.RemoveStereochemistry(m)
            return Chem.MolToSmiles(m, isomericSmiles=True)
        a, b = canonical(ref), canonical(observed)
        return {"status": "match" if a == b else "mismatch",
                "sourceGraphSmiles": a, "reconstructedGraphSmiles": b,
                "scope": "Connectivity, bond orders and formal charges; excludes stereochemistry."}
    except Exception as exc:
        return {"status": "unavailable", "reason": str(exc)}
