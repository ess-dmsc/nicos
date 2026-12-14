from nicos.core import Param, anytype, dictof
from nicos.core.params import Override
from nicos.devices.sample import Sample


class EssSample(Sample):
    """Device that collects the various sample properties specific to
    samples at ESS.
    """

    parameters = {
        "metadata": Param(
            "sample metadata",
            type=dictof(str, anytype),
            settable=True,
            category="sample",
            default={},
        ),
    }

    parameter_overrides = {
        "samples": Override(category="sample"),
    }

    def set_samples(self, samples):
        self.clear()
        for idx, sample in samples.items():
            self.set(idx, sample)

    def _applyParams(self, number, parameters):
        self.samplenumber = number
        self.samplename = parameters["samplename"]
        self._setROParam("target", self.samplename)
        self.metadata = parameters.get("metadata", {})
