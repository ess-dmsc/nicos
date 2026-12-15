from nicos.core.params import Override
from nicos.devices.sample import Sample


class EssSample(Sample):
    """Sample device that is specific to samples at ESS."""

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
