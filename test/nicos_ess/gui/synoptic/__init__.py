# QtWebEngine prints these on the offscreen platform, which has no screen and
# no GPU.  pytest-qt would fail the tests on them.
WEBENGINE_QT_MESSAGES = (
    r"^Qt WebEngine seems to be initialized from a plugin",
    r"^This plugin does not support (grabbing the keyboard|raise\(\)|createPlatformVulkanInstance|propagateSizeHints)",
    r"^QVulkanInstance: Failed to initialize Vulkan",
    r"^SKIA: Failed to begin write access",
    r"^QObject::connect: No such signal QPlatformNativeInterface::systemTrayWindowChanged",
)
