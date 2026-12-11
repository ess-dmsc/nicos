description = "system setup"

includes = ["sample_environment_presence"]

group = "lowlevel"

sysconfig = dict(
    cache="localhost",
    instrument="SKADI",
    experiment="Exp",
    datasinks=["conssink", "daemonsink", "liveview"],
)

modules = ["nicos.commands.standard", "nicos_ess.commands"]

devices = dict(
    SKADI=device(
        "nicos.devices.instrument.Instrument",
        description="instrument object",
        instrument="SKADI",
        responsible="A Person <a.person@ess.eu>",
        website="https://europeanspallationsource.se/instruments/skadi",
    ),
    Sample=device(
        "nicos_ess.devices.sample.EssSample",
        description="The currently used sample",
    ),
    Exp=device(
        "nicos_ess.devices.experiment.EssExperiment",
        description="experiment object",
        dataroot="/opt/nicos-data",
        sample="Sample",
        cache_filepath="/opt/nicos-data/cached_proposals.json",
    ),
    conssink=device("nicos_ess.devices.datasinks.console_scan_sink.ConsoleScanSink"),
    daemonsink=device(
        "nicos.devices.datasinks.DaemonSink",
    ),
    liveview=device(
        "nicos_ess.devices.datasinks.live_view.ReducedLiveViewSink",
    ),
    KafkaForwarder=device(
        "nicos_ess.devices.forwarder.EpicsKafkaForwarder",
        description="Monitors the status of the Forwarder",
        statustopic=["skadi_forwarder_dynamic_status"],
        config_topic="skadi_forwarder_dynamic_config",
        brokers=configdata("config.KAFKA_BROKERS"),
    ),
    NexusStructure_Basic=device(
        "nicos_ess.devices.datasinks.nexus_structure.NexusStructureJsonFile",
        description="Provides the NeXus structure",
        nexus_config_path="nexus-json-templates/skadi/skadi-dynamic.json",
        instrument_name="skadi",
        visibility=(),
    ),
    NexusStructure=device(
        "nicos.devices.generic.DeviceAlias",
        alias="NexusStructure_Basic",
        devclass="nicos_ess.devices.datasinks.nexus_structure.NexusStructureJsonFile",
    ),
    FileWriter=device(
        "nicos_ess.devices.datasinks.file_writer.FileWriter",
        description="Starts and stops file writing jobs",
        brokers=configdata("config.KAFKA_BROKERS"),
        statustopic=["skadi_filewriter", "ess_filewriter_status"],
        pool_topic="ess_filewriter_pool",
        instrument_topic="skadi_filewriter",
        nexus="NexusStructure",
        unit="",
    ),
)
