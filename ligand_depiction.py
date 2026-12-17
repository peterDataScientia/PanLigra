"""Preserve the input ligand's stereochemistry in 2D depictions."""
from rdkit import Chem
from rdkit.Chem import rdDepictor


def prepare_ligand_depiction(molecule):
    """Return an independent 2D molecule; never re-embed a docking pose.

    Bond orders are those of the reconstructed input. 3D stereo is assigned
    before replacing the conformer, and RDKit chooses wedge bonds in 2D.
    Keep explicit polar hydrogens for the interaction anchors.
    """
    mol = Chem.Mol(molecule)
    if mol.GetNumConformers() and mol.GetConformer().Is3D():
        Chem.AssignStereochemistryFrom3D(mol, replaceExistingTags=True)
    # Isotopic hydrogens are retained by RemoveHs by default. Temporarily mark
    # ordinary polar H atoms rather than changing their atomic number.
    marker = "_panligra_polar_h"
    for atom in mol.GetAtoms():
        if (atom.GetAtomicNum() == 1 and atom.GetIsotope() == 0
                and atom.GetDegree() == 1
                and atom.GetNeighbors()[0].GetAtomicNum() in (7, 8, 16)):
            atom.SetBoolProp(marker, True)
            atom.SetIsotope(2)
    params = Chem.RemoveHsParameters()
    params.removeIsotopes = False
    mol = Chem.RemoveHs(mol, params)
    for atom in mol.GetAtoms():
        if atom.HasProp(marker):
            atom.SetIsotope(0)
            atom.ClearProp(marker)
    Chem.AssignStereochemistry(mol, cleanIt=True, force=True)
    try:
        Chem.Kekulize(mol, clearAromaticFlags=False)
    except Exception:
        pass
    rdDepictor.Compute2DCoords(mol)
    Chem.WedgeMolBonds(mol, mol.GetConformer())
    return mol


def bond_stereo_kind(bond):
    """RDKit wedge direction is from the bond's begin atom to its end."""
    if bond.GetBondDir() == Chem.BondDir.BEGINWEDGE:
        return "wedge"
    if bond.GetBondDir() == Chem.BondDir.BEGINDASH:
        return "dash"
    return None
