#   ----------------------------------------------------------------------------
#   "THE BEER-WARE LICENSE" (Revision 42):
#   Daniel Kratzert <dkratzert@gmx.de> wrote this file.  As long as you retain
#   this notice you can do whatever you want with this stuff. If we meet some day,
#   and you think this stuff is worth it, you can buy me a beer in return.
#   Dr. Daniel Kratzert
#   ----------------------------------------------------------------------------
import unittest
from pathlib import Path
from types import SimpleNamespace


from qtpy.QtWidgets import QApplication

from finalcif.cif.cif_file_io import CifContainer
from finalcif.gui.custom_classes import Column
from finalcif.tools.squeeze import (append_unknown_solvent, build_details_text, electrons_from_formula,
                                    format_void_contents, has_unassigned_solvent, remove_unknown_solvent,
                                    split_multiplier, summarize_void_contents)
from tests.helpers import AppWindowTestCase

data = Path('tests')


app = QApplication.instance()
if app is None:
    app = QApplication([])

FIXTURES = data / 'fixtures'
SQF_FILE = FIXTURES / 'squeeze_test.sqf'
SMTBX_FILE = FIXTURES / 'smtbx_test.cif'


# ---------------------------------------------------------------------------
# Helper: build a minimal CIF with a SQUEEZE loop already loaded
# ---------------------------------------------------------------------------

def _make_cif_with_squeeze_loop() -> CifContainer:
    """Return a CifContainer that already has the SQUEEZE void loop populated."""
    cif = CifContainer(SQF_FILE)
    return cif


# ---------------------------------------------------------------------------
# electrons_from_formula
# ---------------------------------------------------------------------------

class TestElectronsFromFormula(unittest.TestCase):

    def test_water(self):
        # H2O: H=1*2 + O=8 = 10
        self.assertEqual(10, electrons_from_formula('H2O'))

    def test_two_water(self):
        # 2(H2O) = 20
        self.assertEqual(20, electrons_from_formula('2(H2O)'))

    def test_thf(self):
        # C4H8O: C=6*4 + H=1*8 + O=8 = 40
        self.assertEqual(40, electrons_from_formula('C4H8O'))

    def test_dcm(self):
        # CH2Cl2: C=6 + H=1*2 + Cl=17*2 = 42
        self.assertEqual(42, electrons_from_formula('CH2Cl2'))

    def test_empty_formula(self):
        self.assertEqual(0, electrons_from_formula(''))

    def test_question_mark(self):
        self.assertEqual(0, electrons_from_formula('?'))

    def test_none_like(self):
        self.assertEqual(0, electrons_from_formula('.'))

    def test_unknown_element(self):
        # Unknown element 'Xx' contributes 0
        self.assertEqual(0, electrons_from_formula('Xx2'))

    def test_mixed(self):
        # C4H8O + H2O part 2*(H2O) = 40 + 20 — not mixed in one call but individually fine
        self.assertEqual(40, electrons_from_formula('C4H8O'))
        self.assertEqual(20, electrons_from_formula('2(H2O)'))

    def test_nested_parens(self):
        # Diethyl ether: C4H10O
        self.assertEqual(42, electrons_from_formula('(C2H5)2O'))

    def test_space_separated_formula(self):
        # "Os S O F" should be equivalent to "OsSOF": Os=76 + S=16 + O=8 + F=9 = 109
        self.assertEqual(electrons_from_formula('OsSOF'), electrons_from_formula('Os S O F'))
        self.assertEqual(109, electrons_from_formula('Os S O F'))

    def test_leading_multiplier_no_space(self):
        # "2C6H5CH(CH3)2" (cumene × 2) = C18H24 = 132 electrons
        self.assertEqual(132, electrons_from_formula('2C6H5CH(CH3)2'))
        self.assertEqual(electrons_from_formula('2 C6H5CH(CH3)2'), electrons_from_formula('2C6H5CH(CH3)2'))


# ---------------------------------------------------------------------------
# build_details_text
# ---------------------------------------------------------------------------

class TestBuildDetailsText(unittest.TestCase):

    def test_single_void(self):
        rows = [{'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': 'CH2Cl2'}]
        text = build_details_text(rows)
        self.assertIn('CH2Cl2', text)
        self.assertIn('42', text)
        self.assertIn('248.3', text)
        self.assertIn('SQUEEZE', text)

    def test_two_voids(self):
        rows = [
            {'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': 'CH2Cl2'},
            {'nr': 2, 'volume': '98.1', 'electrons_platon': '18', 'formula': '3(H2O)'},
        ]
        text = build_details_text(rows)
        self.assertEqual(2, text.count('SQUEEZE'))

    def test_empty_formula_skipped(self):
        rows = [{'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': ''}]
        self.assertEqual('', build_details_text(rows))

    def test_question_mark_skipped(self):
        rows = [{'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': '?'}]
        self.assertEqual('', build_details_text(rows))


# ---------------------------------------------------------------------------
# SqueezeSolventDialog – structural / logic tests (no window shown)
# ---------------------------------------------------------------------------

class TestSqueezeSolventDialog(unittest.TestCase):

    def setUp(self):
        from finalcif.gui.squeeze_dialog import SqueezeSolventDialog
        self.SqueezeSolventDialog = SqueezeSolventDialog
        self.cif = _make_cif_with_squeeze_loop()

    def tearDown(self):
        if hasattr(self, 'dialog'):
            self.dialog.close()

    def _make_dialog(self) -> 'SqueezeSolventDialog':
        dlg = self.SqueezeSolventDialog(cif=self.cif)
        self.dialog = dlg
        return dlg

    def test_dialog_opens(self):
        dlg = self._make_dialog()
        self.assertIsNotNone(dlg)

    def test_table_has_two_rows(self):
        dlg = self._make_dialog()
        self.assertEqual(2, dlg.table.rowCount())

    def test_platon_electron_count_is_correct(self):
        dlg = self._make_dialog()
        # From fixture: void 1 has 42 electrons
        elec_item = dlg.table.item(0, 2)  # _COL_ELEC_PLATON
        self.assertEqual('42', elec_item.text())

    def test_formula_column_is_editable(self):
        dlg = self._make_dialog()
        from qtpy.QtCore import Qt
        item = dlg.table.item(0, 3)  # _COL_FORMULA
        self.assertTrue(bool(item.flags() & Qt.ItemFlag.ItemIsEditable))

    def test_volume_column_is_not_editable(self):
        dlg = self._make_dialog()
        from qtpy.QtCore import Qt
        item = dlg.table.item(0, 1)  # _COL_VOL
        self.assertFalse(bool(item.flags() & Qt.ItemFlag.ItemIsEditable))

    def test_fill_down_copies_formula(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')
        dlg.fill_down_btn.click()
        self.assertEqual('CH2Cl2', dlg.formula_for_row(1))

    def test_calculated_electrons_correct(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')  # 42 electrons
        self.assertEqual('42', dlg.table.item(0, 4).text())  # _COL_ELEC_CALC

    def test_delta_is_zero_for_exact_match(self):
        dlg = self._make_dialog()
        # Void 1 has 42 PLATON electrons; CH2Cl2 also has 42 electrons
        dlg.table.item(0, 3).setText('CH2Cl2')
        self.assertEqual('0', dlg.delta_for_row(0))

    def test_delta_coloring_ok(self):
        """Delta within ±5 should get green background."""
        from qtpy.QtGui import QColor
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')  # Δ = 0
        delta_item = dlg.table.item(0, 5)  # _COL_DELTA
        self.assertEqual(QColor(200, 255, 200), delta_item.background().color())

    def test_delta_coloring_warn(self):
        """Delta > 5 should get red background."""
        from qtpy.QtGui import QColor
        dlg = self._make_dialog()
        # C6H6 = 6*6 + 1*6 = 42 electrons; but void 1 has 42 — use H2O (10e) for red
        dlg.table.item(0, 3).setText('H2O')  # Δ = 10 - 42 = -32
        delta_item = dlg.table.item(0, 5)
        self.assertEqual(QColor(255, 200, 200), delta_item.background().color())

    def test_empty_formula_clears_delta_and_colors(self):
        """Clearing the formula should reset Δ and both calc/delta cells to neutral."""
        from qtpy.QtGui import QColor
        dlg = self._make_dialog()
        # First set a formula to get a colored delta
        dlg.table.item(0, 3).setText('H2O')
        # Now clear it
        dlg.table.item(0, 3).setText('')
        delta_item = dlg.table.item(0, 5)   # _COL_DELTA
        calc_item = dlg.table.item(0, 4)    # _COL_ELEC_CALC
        self.assertEqual('', delta_item.text())
        self.assertEqual('', calc_item.text())
        self.assertEqual(QColor(255, 255, 255), delta_item.background().color())
        self.assertEqual(QColor(255, 255, 255), calc_item.background().color())

    def test_manual_details_edit_not_overwritten(self):
        """If user has edited the details text, formula changes should not overwrite it."""
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')   # trigger auto-generation
        dlg.details_edit.setPlainText('My custom text')  # simulate user edit
        dlg.table.item(0, 3).setText('3(H2O)')   # change formula
        self.assertEqual('My custom text', dlg.details_edit.toPlainText())

    def test_auto_details_generated_before_manual_edit(self):
        """Auto-generation works normally until the user touches the text area."""
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')
        text_after_auto = dlg.details_edit.toPlainText()
        self.assertIn('CH2Cl2', text_after_auto)
        # Change formula — should still auto-update (no user edit yet)
        dlg.table.item(0, 3).setText('H2O')
        self.assertIn('H2O', dlg.details_edit.toPlainText())
        self.assertNotIn('CH2Cl2', dlg.details_edit.toPlainText())

    def test_details_auto_generated(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')
        text = dlg.details_edit.toPlainText()
        self.assertIn('CH2Cl2', text)
        self.assertIn('SQUEEZE', text)

    def test_accept_writes_to_cif(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')
        dlg.table.item(1, 3).setText('3(H2O)')
        dlg._on_accept()
        contents = self.cif.get_loop_column('_platon_squeeze_void_content')
        self.assertEqual('CH2Cl2', contents[0])
        self.assertEqual('3(H2O)', contents[1])

    def test_solvent_name_is_converted_to_formula(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('2 thf')
        self.assertEqual('2(C4H8O)', dlg.formula_for_row(0))
        self.assertIn('2(C4H8O)', dlg.details_edit.toPlainText())
        dlg._on_accept()
        contents = self.cif.get_loop_column('_platon_squeeze_void_content')
        self.assertEqual('2(C4H8O)', contents[0])

    def test_solvent_name_electron_count(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('toluene')
        self.assertEqual('50', dlg.table.item(0, 4).text())

    def test_fill_down_resolves_solvent_name(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('water')
        dlg._fill_down()
        self.assertEqual('H2O', dlg.formula_for_row(1))

    def test_accept_writes_details_to_cif(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('CH2Cl2')
        dlg._on_accept()
        details = self.cif['_platon_squeeze_details']
        self.assertIn('CH2Cl2', details)
        self.assertIn('SQUEEZE', details)

    def test_existing_details_shown_as_utf8(self):
        """CIF markup in an existing details value must be shown as unquoted utf-8."""
        self.cif.set_pair_delimited('_platon_squeeze_details',
                                    'The H2O molecule in a void of 13 \u212b\u00b3 was treated by SQUEEZE.')
        dlg = self._make_dialog()
        text = dlg.details_edit.toPlainText()
        self.assertIn('13 \u212b\u00b3', text)
        self.assertNotIn(r'\%A', text)
        self.assertNotIn('^3^', text)

    def test_utf8_details_are_re_encoded_on_accept(self):
        dlg = self._make_dialog()
        dlg.details_edit.setPlainText('A void of 13 \u212b\u00b3 was treated by SQUEEZE.')
        dlg._on_accept()
        self.assertIn(r'13 \%A^3^', self.cif.block.find_value('_platon_squeeze_details'))

    def test_details_key_property(self):
        dlg = self._make_dialog()
        self.assertEqual('_platon_squeeze_details', dlg.details_key)

    def test_details_text_property(self):
        dlg = self._make_dialog()
        dlg.details_edit.setPlainText('  some text  ')
        self.assertEqual('some text', dlg.details_text)

    def test_fill_down_with_single_row(self):
        """Fill-down on a single-void structure should not raise."""
        # Build a CIF with only one void
        sqf_text = (
            'data_single\n'
            'loop_\n'
            ' _platon_squeeze_void_nr\n'
            ' _platon_squeeze_void_volume\n'
            ' _platon_squeeze_void_count_electrons\n'
            ' _platon_squeeze_void_content\n'
            ' _platon_squeeze_void_probe_radius\n'
            '  1  100.0  20  ?  1.20\n'
        )
        import tempfile
        with tempfile.NamedTemporaryFile(suffix='.cif', mode='w', delete=False) as f:
            f.write(sqf_text)
            tmp_path = Path(f.name)
        dlg = None
        try:
            cif = CifContainer(tmp_path)
            dlg = self.SqueezeSolventDialog(cif=cif)
            dlg.table.item(0, 3).setText('H2O')
            dlg.fill_down_btn.click()  # Should not raise
            self.assertEqual('H2O', dlg.formula_for_row(0))
        finally:
            tmp_path.unlink(missing_ok=True)
            if dlg is not None:
                dlg.close()

    def test_summary_empty_without_formulae(self):
        dlg = self._make_dialog()
        self.assertEqual('', dlg.summary_label.text())

    def test_summary_shows_total_per_cell(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('1.5(C5H10)')
        dlg.table.item(1, 3).setText('1.5(C5H10)')
        self.assertIn('Total per unit cell: 3(C5H10) (120 electrons)', dlg.summary_label.text())
        self.assertNotIn('per formula unit', dlg.summary_label.text())

    def test_summary_shows_per_formula_unit(self):
        self.cif['_cell_formula_units_Z'] = '4'
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('1.5(C5H10)')
        dlg.table.item(1, 3).setText('1.5(C5H10)')
        self.assertIn('per formula unit (Z = 4): 0.75(C5H10)', dlg.summary_label.text())


class TestVoidContentSummary(unittest.TestCase):

    def test_split_multiplier(self):
        self.assertEqual((1.5, 'C5H10'), split_multiplier('1.5(C5H10)'))
        self.assertEqual((2.0, 'H2O'), split_multiplier('2 H2O'))
        self.assertEqual((1.0, 'C4H8O'), split_multiplier('thf'))
        self.assertEqual((2.0, 'C6H5CH(CH3)2'), split_multiplier('2C6H5CH(CH3)2'))
        self.assertEqual((1.0, '(C2H5)2O'), split_multiplier('(C2H5)2O'))

    def test_identical_fragments_are_summed(self):
        totals = summarize_void_contents(['1.5(C5H10)', 'C5H10, 2(H2O)', '?', ''])
        self.assertEqual({'C5H10': 2.5, 'H2O': 2.0}, totals)

    def test_format_divides_by_z(self):
        self.assertEqual('0.75(C5H10), H2O', format_void_contents({'C5H10': 1.5, 'H2O': 2.0}, divisor=2))

    def test_format_without_divisor(self):
        self.assertEqual('1.5(C5H10)', format_void_contents({'C5H10': 1.5}))


# ---------------------------------------------------------------------------
# build_details_text – smtbx method
# ---------------------------------------------------------------------------

class TestBuildDetailsTextSmtbx(unittest.TestCase):

    def test_default_method_is_squeeze(self):
        """build_details_text() without method argument should generate SQUEEZE text."""
        rows = [{'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': 'CH2Cl2'}]
        text = build_details_text(rows)
        self.assertIn('SQUEEZE', text)
        self.assertNotIn('SMTBX', text)

    def test_smtbx_mentions_olex2(self):
        rows = [{'nr': 1, 'volume': '471.7', 'electrons_platon': '165.7', 'formula': '16(H2O)'}]
        text = build_details_text(rows, method='smtbx')
        self.assertIn('Olex2', text)
        self.assertIn('SMTBX', text)
        self.assertNotIn('SQUEEZE', text)

    def test_smtbx_includes_formula_and_volume(self):
        rows = [{'nr': 1, 'volume': '471.7', 'electrons_platon': '165.7', 'formula': '16(H2O)'}]
        text = build_details_text(rows, method='smtbx')
        self.assertIn('16(H2O)', text)
        self.assertIn('471.7', text)

    def test_squeeze_still_mentions_squeeze(self):
        rows = [{'nr': 1, 'volume': '248.3', 'electrons_platon': '42', 'formula': 'CH2Cl2'}]
        text = build_details_text(rows, method='squeeze')
        self.assertIn('SQUEEZE', text)
        self.assertNotIn('SMTBX', text)


# ---------------------------------------------------------------------------
# SqueezeSolventDialog – smtbx masks mode
# ---------------------------------------------------------------------------

class TestSmtbxMasksDialog(unittest.TestCase):

    def setUp(self):
        from finalcif.gui.squeeze_dialog import SqueezeSolventDialog
        self.SqueezeSolventDialog = SqueezeSolventDialog
        self.cif = CifContainer(SMTBX_FILE)

    def tearDown(self):
        if hasattr(self, 'dialog'):
            self.dialog.close()

    def _make_dialog(self) -> 'SqueezeSolventDialog':
        dlg = self.SqueezeSolventDialog(cif=self.cif)
        self.dialog = dlg
        return dlg

    def test_auto_detects_smtbx_mode(self):
        from finalcif.gui.squeeze_dialog import SqueezeMode
        dlg = self._make_dialog()
        self.assertEqual(SqueezeMode.SMTBX, dlg._loop_mode)

    def test_title_reflects_smtbx(self):
        dlg = self._make_dialog()
        self.assertIn('SMTBX', dlg.windowTitle())
        self.assertIn('Olex2', dlg.windowTitle())

    def test_table_has_two_rows(self):
        dlg = self._make_dialog()
        self.assertEqual(2, dlg.table.rowCount())

    def test_electron_count_loaded(self):
        dlg = self._make_dialog()
        # Fixture: both voids have 165.7 electrons
        elec_item = dlg.table.item(0, 2)  # _COL_ELEC_PLATON
        self.assertEqual('165.7', elec_item.text())

    def test_volume_loaded(self):
        dlg = self._make_dialog()
        vol_item = dlg.table.item(0, 1)  # _COL_VOL
        self.assertEqual('471.7', vol_item.text())

    def test_formula_editable(self):
        dlg = self._make_dialog()
        from qtpy.QtCore import Qt
        item = dlg.table.item(0, 3)  # _COL_FORMULA
        self.assertTrue(bool(item.flags() & Qt.ItemFlag.ItemIsEditable))

    def test_fill_down_works(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('16(H2O)')
        dlg.fill_down_btn.click()
        self.assertEqual('16(H2O)', dlg.formula_for_row(1))

    def test_details_mentions_smtbx(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('16(H2O)')
        text = dlg.details_edit.toPlainText()
        self.assertIn('SMTBX', text)
        self.assertIn('Olex2', text)

    def test_accept_writes_content_to_cif(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('16(H2O)')
        dlg.table.item(1, 3).setText('16(H2O)')
        dlg._on_accept()
        contents = self.cif.get_loop_column('_smtbx_masks_void_content')
        self.assertEqual('16(H2O)', contents[0])
        self.assertEqual('16(H2O)', contents[1])

    def test_accept_writes_details_to_cif(self):
        dlg = self._make_dialog()
        dlg.table.item(0, 3).setText('16(H2O)')
        dlg._on_accept()
        details = self.cif['_smtbx_masks_special_details']
        self.assertIn('16(H2O)', details)
        self.assertIn('SMTBX', details)

    def test_details_key_property(self):
        dlg = self._make_dialog()
        self.assertEqual('_smtbx_masks_special_details', dlg.details_key)

    def test_explicit_mode_parameter(self):
        """Passing SqueezeMode.SMTBX explicitly should work even if auto-detection would differ."""
        from finalcif.gui.squeeze_dialog import SqueezeMode
        dlg = self.SqueezeSolventDialog(cif=self.cif, mode=SqueezeMode.SMTBX)
        self.dialog = dlg
        self.assertEqual(SqueezeMode.SMTBX, dlg._loop_mode)
        dlg.close()

    def test_invalid_mode_raises_type_error(self):
        """Passing an invalid mode should raise TypeError."""
        with self.assertRaises(TypeError):
            self.SqueezeSolventDialog(cif=self.cif, mode='invalid')


# ---------------------------------------------------------------------------
# has_smtbx_masks_loop helper
# ---------------------------------------------------------------------------

class TestHasSmtbxMasksLoop(unittest.TestCase):

    def test_detects_smtbx_loop(self):
        from finalcif.gui.squeeze_dialog import has_smtbx_masks_loop
        cif = CifContainer(SMTBX_FILE)
        self.assertTrue(has_smtbx_masks_loop(cif))

    def test_squeeze_cif_has_no_smtbx_loop(self):
        from finalcif.gui.squeeze_dialog import has_smtbx_masks_loop
        cif = CifContainer(SQF_FILE)
        self.assertFalse(has_smtbx_masks_loop(cif))


# ---------------------------------------------------------------------------
# Unassigned solvent marker for the moiety formula
# ---------------------------------------------------------------------------

class TestUnassignedSolvent(unittest.TestCase):

    def test_squeeze_loop_without_content_is_unassigned(self):
        self.assertTrue(has_unassigned_solvent(CifContainer(SQF_FILE)))

    def test_smtbx_loop_without_content_is_unassigned(self):
        self.assertTrue(has_unassigned_solvent(CifContainer(SMTBX_FILE)))

    def test_cif_without_void_loop_is_not_unassigned(self):
        cif = CifContainer((data / 'examples/1979688.cif').absolute())
        self.assertFalse(has_unassigned_solvent(cif))

    def test_assigned_void_content_is_not_unassigned(self):
        cif = CifContainer(SQF_FILE)
        loop = cif.get_loop('_platon_squeeze_void_nr')
        cif.block.find(loop.tags)[0][6] = 'C4H8O'
        self.assertFalse(has_unassigned_solvent(cif))

    def test_marker_is_appended(self):
        self.assertEqual('C6 H6, 2(H2 O) [+ solvent]',
                         append_unknown_solvent('C6 H6, 2(H2 O)'))

    def test_sum_formula_gets_the_same_marker(self):
        self.assertEqual('C126 H111.89 Al2 B2 F73.11 N6 O9 P [+ solvent]',
                         append_unknown_solvent('C126 H111.89 Al2 B2 F73.11 N6 O9 P'))

    def test_marker_is_added_only_once(self):
        once = append_unknown_solvent('C6 H6')
        self.assertEqual(once, append_unknown_solvent(once))

    def test_marker_wrapped_across_cif_lines_is_not_duplicated(self):
        """A long formula is folded at 80 characters, splitting the marker."""
        wrapped = ('2(C16 Al F36 O4 1-), C76 H95 B2 N6 O P 2+, '
                   '1.111(C6 H5 F), 1.889(C6 H6) [+ \nsolvent]')
        result = append_unknown_solvent(wrapped)
        self.assertEqual(1, result.count('[+ solvent]'))
        self.assertEqual('2(C16 Al F36 O4 1-), C76 H95 B2 N6 O P 2+, '
                         '1.111(C6 H5 F), 1.889(C6 H6) [+ solvent]', result)

    def test_legacy_marker_spelling_is_replaced(self):
        self.assertEqual('C6 H6 [+ solvent]', append_unknown_solvent('C6 H6 +[solvent]'))

    def test_marker_can_be_removed(self):
        self.assertEqual('C6 H6', remove_unknown_solvent('C6 H6 [+ solvent]'))
        self.assertEqual('C6 H6', remove_unknown_solvent('C6 H6 [+ \nsolvent]'))
        self.assertEqual('C6 H6', remove_unknown_solvent('C6 H6'))

    def test_empty_formula_stays_empty(self):
        self.assertEqual('', append_unknown_solvent(''))
        self.assertEqual('?', append_unknown_solvent('?'))


# ---------------------------------------------------------------------------
# AppWindow refresh after the dialog was accepted
# ---------------------------------------------------------------------------

class TestAppWindowRefreshAfterSqueezeDialog(AppWindowTestCase):
    """The values written by the dialog must show up without leaving the page."""

    def setUp(self) -> None:
        super().setUp()
        from finalcif.appwindow import AppWindow
        self.testcif = (data / 'examples/1979688.cif').absolute()
        self.app = AppWindow(file=self.testcif)

    def tearDown(self) -> None:
        self.app.cif.finalcif_file.unlink(missing_ok=True)
        (data / 'examples/1979688-finalcif_changes.cif').unlink(missing_ok=True)
        super().tearDown()

    @staticmethod
    def _fake_dialog(text: str = 'Solvent removed with SQUEEZE') -> SimpleNamespace:
        return SimpleNamespace(details_key='_platon_squeeze_details', details_text=text)

    def _scattering_loop_value(self) -> str:
        page = self.app.ui.loops_page
        for index in range(page.tab_widget.count()):
            if page.tab_widget.tabToolTip(index) == '_atom_type_symbol':
                return page.tab_widget.widget(index).model().index(0, 2).data()
        self.fail('Scattering loop tab not found')

    def test_details_row_is_updated_in_main_table(self):
        self.app._refresh_after_squeeze_dialog(self._fake_dialog())
        text = self.app.ui.cif_main_table.getTextFromKey('_platon_squeeze_details', Column.EDIT)
        self.assertEqual('Solvent removed with SQUEEZE', text)

    def test_new_details_row_is_not_too_high(self):
        table = self.app.ui.cif_main_table
        self.app.show()
        table.resize(1600, 800)
        QApplication.processEvents()
        details = ('The C5H8 molecule (38 electrons) in a void of 248.3 \u00c5\u00b3 was treated by SQUEEZE.\n'
                   'The 2(H2O) molecule (20 electrons) in a void of 98.1 \u00c5\u00b3 was treated by SQUEEZE.')
        self.app._refresh_after_squeeze_dialog(self._fake_dialog(details))
        row = table.row_from_key('_platon_squeeze_details')
        self.assertLess(table.rowHeight(row), 80)

    def test_loops_page_is_reloaded_when_visible(self):
        self.app._on_go_to_loops_page()
        loop = self.app.cif.get_loop('_atom_type_symbol')
        self.app.cif.block.find(loop.tags)[0][2] = '9.876'
        self.app._refresh_after_squeeze_dialog(self._fake_dialog())
        self.assertEqual('9.876', self._scattering_loop_value())

    def test_loops_page_not_reloaded_when_not_visible(self):
        self.app._on_go_to_loops_page()
        before = self._scattering_loop_value()
        self.app.ui.MainStackedWidget.got_to_main_page()
        loop = self.app.cif.get_loop('_atom_type_symbol')
        self.app.cif.block.find(loop.tags)[0][2] = '9.876'
        self.app._refresh_after_squeeze_dialog(self._fake_dialog())
        self.assertEqual(before, self._scattering_loop_value())


class TestAppWindowSqueezedSolventMarker(AppWindowTestCase):
    """The generated moiety formula is marked when solvent was squeezed away."""

    def setUp(self) -> None:
        super().setUp()
        from finalcif.appwindow import AppWindow
        self.testcif = (data / 'examples/1979688.cif').absolute()
        self.app = AppWindow(file=self.testcif)

    def tearDown(self) -> None:
        self.app.cif.finalcif_file.unlink(missing_ok=True)
        (data / 'examples/1979688-finalcif_changes.cif').unlink(missing_ok=True)
        super().tearDown()

    def _add_empty_squeeze_loop(self) -> None:
        loop = self.app.cif.init_loop(['_platon_squeeze_void_nr',
                                       '_platon_squeeze_void_volume',
                                       '_platon_squeeze_void_count_electrons',
                                       '_platon_squeeze_void_content'])
        loop.add_row(['1', '248.3', '42', '?'])

    def test_no_marker_without_squeeze_loop(self):
        self.assertEqual('C6 H6', self.app._with_squeezed_solvent('C6 H6'))

    def test_marker_added_for_unassigned_squeeze_void(self):
        self._add_empty_squeeze_loop()
        self.assertEqual('C6 H6 [+ solvent]', self.app._with_squeezed_solvent('C6 H6'))

    def test_sum_and_moiety_formula_are_marked(self):
        table = self.app.ui.cif_main_table
        table.setText(key='_chemical_formula_moiety', txt='C38 H38 O12', column=Column.EDIT)
        self._add_empty_squeeze_loop()
        self.app.mark_squeezed_solvent_in_formulas()
        self.assertIn('[+ solvent]',
                      table.getTextFromKey(key='_chemical_formula_sum', col=Column.EDIT))
        self.assertEqual('C38 H38 O12 [+ solvent]',
                         table.getTextFromKey(key='_chemical_formula_moiety', col=Column.EDIT))

    def test_formulas_are_untouched_without_squeezed_solvent(self):
        table = self.app.ui.cif_main_table
        self.app.mark_squeezed_solvent_in_formulas()
        self.assertEqual('', table.getTextFromKey(key='_chemical_formula_sum', col=Column.EDIT))

    def test_marking_twice_adds_one_marker(self):
        table = self.app.ui.cif_main_table
        self._add_empty_squeeze_loop()
        self.app.mark_squeezed_solvent_in_formulas()
        self.app.mark_squeezed_solvent_in_formulas()
        sum_formula = table.getTextFromKey(key='_chemical_formula_sum', col=Column.EDIT)
        self.assertEqual(1, sum_formula.count('[+ solvent]'))

    def test_wrapped_marker_from_a_previous_save_is_not_duplicated(self):
        """Reopening a saved file must not add a second marker.

        Saving folds a long formula at 80 characters, which splits the marker
        across two lines; the table then holds '[+ \\nsolvent]'.
        """
        table = self.app.ui.cif_main_table
        table.setText(key='_chemical_formula_moiety',
                      txt='2(C16 Al F36 O4), C76 H95 B2 N6 O P, 1.889(C6 H6) [+ \nsolvent]',
                      column=Column.EDIT)
        self._add_empty_squeeze_loop()
        self.app.mark_squeezed_solvent_in_formulas()
        moiety = table.getTextFromKey(key='_chemical_formula_moiety', col=Column.EDIT)
        self.assertEqual(1, moiety.count('solvent]'))
        self.assertEqual('2(C16 Al F36 O4), C76 H95 B2 N6 O P, 1.889(C6 H6) [+ solvent]', moiety)


if __name__ == '__main__':
    unittest.main()
