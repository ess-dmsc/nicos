from nicos.commands import usercommand
from nicos.commands.device import reference
from nicos.core.spm import Dev, spmsyntax
from nicos.devices.abstract import CanReference

__all__ = ["home"]


@usercommand
@spmsyntax(Dev(CanReference))
def home(dev, *args):
    """Home the device if possible. This is equal to performing a reference drive of
    the device.
    """
    reference(dev, *args)
