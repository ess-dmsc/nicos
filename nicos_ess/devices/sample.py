from typing import override

from nicos.core.params import Override
from nicos.devices.sample import Sample


class EssSample(Sample):
    """Device that collects the samples at ESS.

    Each sample is a dict with its name and any properties the user gives it.
    """

    parameter_overrides = {
        "samples": Override(category="sample"),
    }

    @override
    def set(self, number, parameters):
        # every sample has a metadata dict, empty if the user gave no properties
        if "metadata" not in parameters:
            parameters["metadata"] = {}
        Sample.set(self, number, parameters)

    def set_samples(self, samples):
        self.clear()
        for idx, sample in samples.items():
            self.set(idx, sample)
