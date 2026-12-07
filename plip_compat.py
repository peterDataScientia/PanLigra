"""Non-fatal optional InChIKey metadata for PLIP, including metal complexes."""
import re
import warnings

_KEY = re.compile(r"[A-Z]{14}-[A-Z]{10}-[A-Z]")

def ensure_inchikey_support():
    from rdkit import Chem
    from rdkit.Chem import inchi
    from openbabel import pybel

    original = pybel.Molecule.write
    if getattr(original, "_panligra_inchikey", False):
        return

    def write(self, format="smi", filename=None, overwrite=False, opt=None):
        if str(format).lower() != "inchikey" or filename is not None:
            return original(self, format, filename, overwrite, opt or {})
        try:
            key = original(self, format, filename, overwrite, opt or {}).strip()
            if _KEY.fullmatch(key):
                return key + "\n"
        except (ValueError, RuntimeError):
            pass
        try:
            smiles = original(self, "can").strip().split()
            mol = Chem.MolFromSmiles(smiles[0]) if smiles else None
            key = inchi.MolToInchiKey(mol) if mol is not None else ""
            if _KEY.fullmatch(key or ""):
                return key + "\n"
        except (ValueError, RuntimeError):
            pass
        # PLIP writes this optional identifier to its report. Never substitute
        # an invented key or modify the ligand's coordination chemistry.
        warnings.warn("Ligand InChIKey unavailable; retaining original structure and continuing PLIP interaction analysis.", RuntimeWarning, stacklevel=2)
        return ""

    write._panligra_inchikey = True
    pybel.Molecule.write = write
