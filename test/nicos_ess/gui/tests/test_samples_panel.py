"""Tests for the ESS SamplePanel driven by the shared fake daemon."""

from uuid import UUID

import pytest

from test.nicos_ess.gui.helpers import (
    get_panel_by_class,
    single_panel_guiconfig_string,
)

PANEL = "nicos_ess.gui.panels.samples.SamplePanel"
SAMPLES = [
    {"samplename": "name1", "property1": "value1"},
    {"samplename": "name2"},
]


@pytest.fixture
def panel(gui_window_factory, fake_daemon, qtbot):
    fake_daemon.evals["session.experiment.get_samples()"] = SAMPLES
    window = gui_window_factory(guiconfig_string=single_panel_guiconfig_string(PANEL))
    panel = get_panel_by_class(window, PANEL)
    qtbot.waitUntil(lambda: panel.list.count() == len(SAMPLES))
    return panel


def test_selecting_a_sample_shows_its_name_and_properties(panel):
    panel.list.setCurrentRow(0)

    assert panel.txt_sample_name.text() == "name1"
    assert panel.table.item(0, 0).text() == "property1"
    assert panel.table.item(0, 1).text() == "value1"


def test_apply_sends_edited_samples_to_daemon(panel, fake_daemon, qtbot):
    panel.list.setCurrentRow(0)

    panel.table.item(0, 1).setText("value2")
    panel.btn_apply_changes.click()

    qtbot.waitUntil(lambda: bool(fake_daemon.sent_calls()))
    assert fake_daemon.sent_calls() == [
        (
            "Exp.sample.set_samples",
            {
                0: {"samplename": "name1", "property1": "value2"},
                1: {"samplename": "name2"},
            },
        )
    ]


def test_discard_changes_resets_sample_properties(panel):
    panel.list.setCurrentRow(0)
    panel.table.item(0, 1).setText("value2")

    panel.btn_discard_changes.click()

    assert panel.table.item(0, 1).text() == "value1"


def test_discard_changes_resets_sample_name(panel):
    panel.list.setCurrentRow(0)
    panel.txt_sample_name.textEdited.emit("new_name")
    assert panel.list.item(0).text() == "new_name"

    panel.btn_discard_changes.click()

    assert panel.txt_sample_name.text() == "name1"
    assert panel.list.item(0).text() == "name1"


def test_apply_and_discard_only_shown_when_there_are_changes(panel):
    panel.list.setCurrentRow(0)

    assert panel.btn_apply_changes.isHidden()
    assert panel.btn_discard_changes.isHidden()

    panel.txt_sample_name.textEdited.emit("new_name")

    assert not panel.btn_apply_changes.isHidden()
    assert not panel.btn_discard_changes.isHidden()


@pytest.fixture
def panel_with_sample_id(panel):
    panel.set_sample_data(
        [{"samplename": "name1", "sample_id": "scicat-id", "property1": "value1"}]
    )
    panel.update_list_widget_data()
    panel.list.setCurrentRow(0)
    return panel


def test_sample_id_is_not_shown_as_a_property(panel_with_sample_id):
    panel = panel_with_sample_id

    assert panel.table.item(0, 0).text() == "property1"
    assert panel.table.item(1, 0) is None


def test_sample_id_is_kept_when_a_property_is_edited(panel_with_sample_id):
    panel = panel_with_sample_id

    panel.table.item(0, 1).setText("value2")

    assert panel.pending_samples == [
        {"samplename": "name1", "sample_id": "scicat-id", "property1": "value2"}
    ]


def test_duplicated_sample_gets_a_new_sample_id(panel_with_sample_id):
    panel = panel_with_sample_id

    panel.btn_duplicate.click()
    panel.list.setCurrentRow(0)
    panel.btn_duplicate.click()

    original, *copies = panel.pending_samples
    assert original["sample_id"] == "scicat-id"
    ids = [copy.pop("sample_id") for copy in copies]
    assert copies == [{"samplename": "name1", "property1": "value1"}] * 2
    assert ids[0] != ids[1]
    for sample_id in ids:
        assert str(UUID(sample_id, version=4)) == sample_id


def test_new_samples_get_their_own_sample_id(panel):
    panel.btn_new.click()
    panel.btn_new.click()

    new_samples = panel.pending_samples[len(SAMPLES) :]
    ids = [sample.pop("sample_id") for sample in new_samples]
    assert new_samples == [{"samplename": "untitled"}] * 2
    assert ids[0] != ids[1]
    for sample_id in ids:
        assert str(UUID(sample_id, version=4)) == sample_id
