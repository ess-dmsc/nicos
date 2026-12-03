# ruff: noqa: F821
description = "system setup"

group = "lowlevel"

sysconfig = dict(
    cache="localhost",
    instrument="DEMO",
    experiment="Exp",
    datasinks=["conssink", "daemonsink", "liveview"],
)

modules = ["nicos.commands.standard", "nicos_ess.demo.commands.filewriter"]

devices = dict(
    DEMO=device(
        "nicos.devices.instrument.Instrument",
        description="instrument object",
        instrument="DEMO",
        responsible="ECDC <no.reply@ess.eu>",
    ),
    Sample=device(
        "nicos_ess.devices.sample.EssSample",
        description="The currently used sample",
    ),
    Exp=device(
        "nicos_ess.devices.experiment.EssExperiment",
        description="experiment object",
        dataroot="nicos-data",
        sample="Sample",
        cache_filepath="nicos-data/cached_proposals.json",
        scripts_directory="instrument-nicos-scripts"
    ),
    conssink=device(
        "nicos_ess.devices.datasinks.console_scan_sink.ConsoleScanSink",
    ),
    daemonsink=device(
        "nicos.devices.datasinks.DaemonSink",
    ),
    liveview=device(
        "nicos.devices.datasinks.LiveViewSink",
    ),
    FileWriter=device(
        "nicos_ess.demo.devices.file_writer.FileWriter",
        description="Starts and stops file writing jobs",
        unit="",
    ),
)

startupcode = """
printinfo("============================================================")
printinfo("Loading instrument specific commands.")
printinfo("============================================================")
import_instrument_commands()
"""
