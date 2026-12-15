from nicos.core import InvalidValueError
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

    def set(self, number, parameters):
        """Overrides method on base class to remove 'sampledescription'."""
        if number is None:
            raise InvalidValueError(self, "cannot use None as sample number")
        info = self.samples.copy()
        if number in info:
            self.log.warning(
                "overwriting parameters for sample %s (%s)",
                number,
                info[number]["samplename"],
            )
        if "samplename" not in parameters:
            raise InvalidValueError(self, "no sample name specified")
        info[number] = parameters
        self.samples = info

    def _applyParams(self, number, parameters):
        """Overrides method on base class to remove 'sampledescription'."""
        self.samplenumber = number
        self.samplename = parameters["samplename"]
        self._setROParam("target", self.samplename)
