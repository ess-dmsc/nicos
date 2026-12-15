"""LoKI Samples Model."""

import contextlib

from nicos.core import ConfigurationError
from nicos.guisupport.qt import Qt
from nicos.guisupport.tablemodel import TableModel


class SamplesTableModel(TableModel):
    def __init__(self, columns):
        TableModel.__init__(self, list(columns.keys()), None)
        self._raw_data = []
        self._table_data = []
        self.positions = []
        self.columns = columns

    def setData(self, index, value, role):
        if role != Qt.ItemDataRole.EditRole:
            return False

        row, column = self._get_row_and_column(index)
        value = value.strip()
        self._table_data[row][column] = value
        self._raw_data[row][self._headings[column]] = value
        self._emit_update()
        return True

    def headerData(self, section, orientation, role):
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Horizontal
        ):
            return self._headings[section]
        if (
            role == Qt.ItemDataRole.DisplayRole
            and orientation == Qt.Orientation.Vertical
        ):
            return self.positions[section] if section < len(self.positions) else ""

    def set_positions(self, positions):
        self.positions = positions

        while len(self._table_data) < len(self.positions):
            self.insert_row(len(self._table_data))
        self._emit_update()

    def clear(self):
        self.raw_data = []

    def extract_samples(self):
        samples = []
        sample_names = {}
        for index, (pos, sample) in enumerate(
            zip(self.positions, self.raw_data, strict=False)
        ):
            if self._is_sample_defined(sample):
                name = sample.get("Name", "").strip()
                if not name:
                    raise ConfigurationError(f"Position {pos} requires a name.")
                if name in sample_names:
                    raise ConfigurationError(
                        "Sample names must be unique: "
                        f'"{name}" is already used for '
                        f"{sample_names[name]}"
                    )
                sample_names[name] = pos
                details = {}
                details["metadata"] = {
                    self.columns.get(k, k): v for k, v in sample.items() if k != "Name"
                }
                details["position"] = pos
                details["samplename"] = name
                samples.append((index, details))
        return samples

    def _is_sample_defined(self, sample):
        return sample and any(v.strip() for v in sample.values())

    def set_samples(self, samples):
        # If the samples are the wrong format then ignore them.
        # They may have been created for a different sample environment
        # device, such as the rheometer, so are not relevant.
        with contextlib.suppress(Exception):
            raw_data = [{} for _ in self.positions]
            for sample in samples:
                # Extract relevant information from sample metadata
                metadata = sample.get("metadata", {})
                data = {
                    k: metadata[v] for k, v in self.columns.items() if v in metadata
                }
                data["Name"] = sample.get("samplename", "")
                if data and sample["position"] in self.positions:
                    raw_data[self.positions.index(sample["position"])] = data
            while len(raw_data) < len(self.positions):
                raw_data.append({})
            self.raw_data = raw_data[: len(self.positions)]
