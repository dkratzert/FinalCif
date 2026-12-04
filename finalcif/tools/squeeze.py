#   ----------------------------------------------------------------------------
#   "THE BEER-WARE LICENSE" (Revision 42):
#   <dkratzert@gmx.de> wrote this file.  As long as you retain
#   this notice you can do whatever you want with this stuff. If we meet some day,
#   and you think this stuff is worth it, you can buy me a beer in return.
#   Dr. Daniel Kratzert
#   ----------------------------------------------------------------------------
"""
Helper utilities for handling PLATON SQUEEZE structures.
"""
from __future__ import annotations

import re
from typing import Literal, TYPE_CHECKING

from finalcif.cif.atoms import element2num
from finalcif.tools.chemparse import parse_formula, ChemparseError
from finalcif.tools.solvents import resolve_solvent

if TYPE_CHECKING:
    from finalcif.cif.cif_file_io import CifContainer

# Atomic numbers (= electron count for neutral atoms) for elements common in crystallography.
ATOMIC_NUMBERS: dict[str, int] = element2num

# Splits an optional leading multiplier from the rest, e.g. '2(thf)' or '2 thf'.
_MULTIPLIER_RE = re.compile(r'^(\d+(?:\.\d+)?)\s*(.*)$', re.DOTALL)


def resolve_formula(text: str) -> str:
    """Translate a solvent name into its sum formula.

    Accepts an optional leading multiplier, so ``'thf'``, ``'2 thf'`` and
    ``'2(thf)'`` all resolve.  Text that does not name a known solvent is
    returned unchanged, which keeps ordinary formulae such as ``'2(H2O)'``
    working.

    Args:
        text: User input, e.g. ``'2 toluene'``.

    Returns:
        A formula string such as ``'2(C7H8)'``, or *text* unchanged.
    """
    stripped = text.strip()
    if not stripped:
        return text
    multiplier = ''
    remainder = stripped
    match = _MULTIPLIER_RE.match(stripped)
    if match:
        multiplier, remainder = match.group(1), match.group(2).strip()
    remainder = remainder.strip()
    if remainder.startswith('(') and remainder.endswith(')'):
        remainder = remainder[1:-1].strip()
    formula = resolve_solvent(remainder)
    if formula is None:
        return stripped
    if not multiplier or float(multiplier) == 1:
        return formula
    return f'{multiplier}({formula})'


def _is_enclosed_in_parentheses(text: str) -> bool:
    """Return ``True`` when the outermost parentheses of *text* span all of it, e.g. ``'(H2O)'``."""
    if not (text.startswith('(') and text.endswith(')')):
        return False
    depth = 0
    for pos, char in enumerate(text):
        depth += {'(': 1, ')': -1}.get(char, 0)
        if depth == 0 and pos < len(text) - 1:
            return False
    return depth == 0


def split_multiplier(formula: str) -> tuple[float, str]:
    """Split a void content formula into its multiplier and fragment.

    ``'1.5(C5H10)'`` gives ``(1.5, 'C5H10')``, ``'thf'`` gives ``(1.0, 'C4H8O')``.
    """
    text = resolve_formula(formula).strip()
    multiplier = 1.0
    match = _MULTIPLIER_RE.match(text)
    if match and match.group(2).strip():
        multiplier, text = float(match.group(1)), match.group(2).strip()
    if _is_enclosed_in_parentheses(text):
        text = text[1:-1].strip()
    return multiplier, text.replace(' ', '')


def summarize_void_contents(formulas: list[str]) -> dict[str, float]:
    """Sum the multipliers of identical fragments over all voids.

    Args:
        formulas: Void content per void, e.g. ``['1.5(C5H10)', 'C5H10, 2(H2O)']``.

    Returns:
        Fragment to total multiplier, e.g. ``{'C5H10': 2.5, 'H2O': 2.0}``.
    """
    totals: dict[str, float] = {}
    for formula in formulas:
        for component in formula.split(','):
            if component.strip() in _EMPTY_VALUES:
                continue
            multiplier, fragment = split_multiplier(component)
            if fragment:
                totals[fragment] = totals.get(fragment, 0.0) + multiplier
    return totals


def format_void_contents(totals: dict[str, float], divisor: float = 1.0) -> str:
    """Format fragment totals as ``'0.75(C5H10), H2O'``, each multiplier divided by *divisor*."""
    components = []
    for fragment, multiplier in totals.items():
        number = f'{multiplier / divisor:.3f}'.rstrip('0').rstrip('.')
        components.append(fragment if number == '1' else f'{number}({fragment})')
    return ', '.join(components)


def _normalize_squeeze_formula(formula_str: str) -> str:
    """
    Convert leading-multiplier notation to trailing-multiplier notation so
    that ``chemparse.parse_formula`` can handle it.

    SQUEEZE content strings use the crystallographic convention where the
    multiplier precedes the parenthesised group, e.g. ``2(H2O)``.
    ``chemparse`` expects the multiplier to follow the closing parenthesis,
    i.e. ``(H2O)2``.

    Olex2/SMTBX void content strings may also use a space-separated format
    where the multiplier precedes the formula without parentheses, e.g.
    ``1 PF6-`` or ``2 H2O``.

    This function handles both notations:

    * ``N(fragment)`` → ``(fragment)N``
    * ``N fragment``  → ``(fragment)N``  (space-separated, no parentheses)

    Charge indicators (trailing ``+`` or ``-``) are harmless because they are
    treated as unknown elements contributing 0 electrons.

    Args:
        formula_str: Raw formula such as ``'2(H2O)'``, ``'C4H8O'``, or ``'1 PF6-'``.

    Returns:
        Normalised formula string accepted by ``chemparse.parse_formula``.
    """
    formula_str = formula_str.strip()

    # Handle space-separated leading multiplier without parentheses: "2 H2O" → "(H2O)2"
    m = re.match(r'^(\d+(?:\.\d+)?)\s+(.+)$', formula_str)
    if m:
        multiplier, fragment = m.group(1), m.group(2)
        formula_str = f'({fragment}){multiplier}'

    # Handle leading multiplier directly before an element symbol: "2C6H5CH(CH3)2" → "(C6H5CH(CH3)2)2"
    if not m:
        m2 = re.match(r'^(\d+(?:\.\d+)?)([A-Z].*)$', formula_str)
        if m2:
            multiplier, fragment = m2.group(1), m2.group(2)
            formula_str = f'({fragment}){multiplier}'

    # Handle leading multiplier directly before parentheses: "2(H2O)" → "(H2O)2"
    def _swap(match: re.Match) -> str:
        return f'{match.group(1)}({match.group(3)}){match.group(2)}'

    formula_str = re.sub(r'(^|(?<=\s))(\d+(?:\.\d+)?)\(([^()]*)\)', _swap, formula_str)

    # Remove remaining spaces — chemparse requires concatenated symbols (e.g. "Os S O F" → "OsSOF")
    return formula_str.replace(' ', '')


def electrons_from_formula(formula_str: str) -> int:
    """
    Returns the total electron count for a chemical formula string.

    Supports standard crystallographic formulae such as 'C4H8O', '2(H2O)', 'CHCl3'
    as well as common solvent names like 'thf' or '2 toluene'.
    Unknown elements contribute 0 electrons.  Returns 0 for empty / placeholder strings.

    Args:
        formula_str: Chemical formula, e.g. '2(C4H8O)', 'H2O' or '2 thf'.

    Returns:
        Integer electron count, or 0 when the formula cannot be parsed.
    """
    if not formula_str or formula_str.strip() in ('?', '.', ''):
        return 0
    try:
        normalised = _normalize_squeeze_formula(resolve_formula(formula_str))
        atom_dict = parse_formula(normalised)
        return round(sum(ATOMIC_NUMBERS.get(el, 0) * count for el, count in atom_dict.items()))
    except ChemparseError:
        return 0
    except (TypeError, ValueError, KeyError, AttributeError):
        # Unexpected formula format — return 0 to avoid crashing the UI
        return 0


def build_details_text(void_rows: list[dict], method: Literal['squeeze', 'smtbx'] = 'squeeze') -> str:
    """
    Auto-generates a draft details text from void data.

    Each entry in *void_rows* is expected to have the keys:
    ``nr``, ``volume``, ``electrons_platon``, ``formula``.
    Voids without a formula are skipped.

    For PLATON SQUEEZE (*method='squeeze'*) the generated style mirrors the
    example text in ``all_cif_dicts.py``:

        "The C4H8O solvent molecule (42 electrons) disordered in a void of
        248.3 A**3 was treated by SQUEEZE."

    For Olex2/SMTBX solvent masks (*method='smtbx'*) a parallel sentence is
    generated that references the SMTBX mask procedure instead.

    Args:
        void_rows: List of dicts with void metadata and user-provided formula.
        method: Treatment method - ``'squeeze'`` (default) or ``'smtbx'``.

    Returns:
        Multi-sentence details string, or empty string when no formulae are set.
    """
    sentences: list[str] = []
    for row in void_rows:
        formula = (row.get('formula') or '').strip()
        if not formula or formula == '?':
            continue
        volume = row.get('volume', '?')
        calc_e = electrons_from_formula(formula)
        if method == 'smtbx':
            sentences.append(
                f'The {formula} molecule ({calc_e} electrons) '
                f'in a void of {volume} \u212b\u00b3 was treated by the Olex2/SMTBX '
                f'solvent mask procedure.'
            )
        else:
            sentences.append(
                f'The {formula} molecule ({calc_e} electrons) '
                f'in a void of {volume} \u212b\u00b3 was treated by SQUEEZE.'
            )
    return '\n'.join(sentences)


# Marker appended to a formula when solvent was removed from the model
# (PLATON SQUEEZE / Olex2-SMTBX masks) without being assigned a formula.
# The exact spelling matters: PLATON writes ' [+ solvent]' and truncates a
# reported formula at the first ' [' before comparing it with its own value,
# so any other spelling would raise checkCIF's 041/042 alerts.
UNKNOWN_SOLVENT_MARKER: str = '[+ solvent]'

# ``_*_void_content`` tags of the two supported solvent-masking programs.
VOID_CONTENT_TAGS: tuple[str, ...] = (
    '_platon_squeeze_void_content',
    '_smtbx_masks_void_content',
)

_EMPTY_VALUES: frozenset[str] = frozenset({'', '?', '.'})

# Matches the marker no matter how CIF line wrapping distributed the whitespace
# inside it: a long formula is folded at 80 characters, which regularly splits
# '[+ solvent]' into '[+\nsolvent]'.  Also tolerates the older '+[solvent]'
# spelling so that files written by earlier FinalCif versions are repaired.
_SOLVENT_MARKER_RE = re.compile(r'\s*(?:\[\s*\+\s*solvent\s*\]|\+\s*\[\s*solvent\s*\])',
                                re.IGNORECASE)


def has_unassigned_solvent(cif: CifContainer) -> bool:
    """Return ``True`` when solvent was squeezed away but no formula was assigned.

    A structure qualifies when a PLATON SQUEEZE or Olex2/SMTBX void loop exists
    and *none* of its ``void_content`` values names a solvent.

    Args:
        cif: A :class:`~finalcif.cif.cif_file_io.CifContainer`.
    """
    found_loop = False
    for tag in VOID_CONTENT_TAGS:
        try:
            contents = cif.get_loop_column(tag)
        except (AttributeError, RuntimeError, TypeError):
            continue
        if not contents:
            continue
        found_loop = True
        if any(value.strip() not in _EMPTY_VALUES for value in contents):
            return False
    return found_loop


def remove_unknown_solvent(formula: str) -> str:
    """Strip every :data:`UNKNOWN_SOLVENT_MARKER` from *formula*.

    Recognises the marker across a CIF line break and in the legacy
    ``'+[solvent]'`` spelling.
    """
    return _SOLVENT_MARKER_RE.sub('', formula).strip()


def append_unknown_solvent(formula: str) -> str:
    """Append :data:`UNKNOWN_SOLVENT_MARKER` to a sum or moiety *formula*.

    Any marker already present is removed first, so the result carries exactly
    one marker no matter how often the function is applied and no matter how
    CIF line wrapping mangled the whitespace of a previous one.  Empty formulas
    are returned unchanged.
    """
    stripped = formula.strip()
    if not stripped or stripped in _EMPTY_VALUES:
        return formula
    without_marker = remove_unknown_solvent(stripped)
    if not without_marker or without_marker in _EMPTY_VALUES:
        return formula
    return f'{without_marker} {UNKNOWN_SOLVENT_MARKER}'
