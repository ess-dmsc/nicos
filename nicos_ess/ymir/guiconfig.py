"""NICOS GUI default configuration."""

main_window = vbox(
    panel("nicos_ess.gui.panels.dashboard.Dashboard"),
    tabbed(
        ("Experiment", panel("nicos_ess.gui.panels.exp_panel.ExpPanel")),
        ("Samples", panel("nicos_ess.gui.panels.samples.SamplePanel")),
        ("Setup", panel("nicos_ess.gui.panels.setups.SetupsPanel")),
        ("  ", panel("nicos_ess.gui.panels.empty.EmptyPanel")),
        (
            "Instrument interaction",
            hsplit(
                vbox(
                    panel(
                        "nicos_ess.gui.panels.cmdbuilder.CommandPanel",
                    ),
                    tabbed(
                        (
                            "Output",
                            panel(
                                "nicos_ess.gui.panels.console.ConsolePanel",
                                hasinput=False,
                            ),
                        ),
                        ("Scan Plot", panel("nicos_ess.gui.panels.scans.ScansPanel")),
                        (
                            "Live 1",
                            panel(
                                "nicos_ess.gui.panels.liveview.LiveViewPanel", index=1
                            ),
                        ),
                        (
                            "Live 2",
                            panel(
                                "nicos_ess.gui.panels.liveview.LiveViewPanel", index=2
                            ),
                        ),
                        (
                            "Live 3",
                            panel(
                                "nicos_ess.gui.panels.liveview.LiveViewPanel", index=3
                            ),
                        ),
                        (
                            "Chopper",
                            panel("nicos_ess.gui.panels.chopper.ChopperPanel"),
                        ),
                        (
                            "X-ray",
                            panel(
                                "nicos_ess.gui.panels.xray.XrayPanel",
                                status="status_r",
                                beam_align="beam_align_r",
                                xray="xray",
                                voltage="voltage",
                                voltage_r="voltage_r",
                                current="current",
                                current_r="current_r",
                                focus="focus",
                                vacuum="vacuum_r",
                                temperature="temperature_r",
                                align_x="align_x",
                                align_y="align_y",
                                camera="ad_sim_detector",
                                collector="ad_sim_detector_collector",
                                source_motor="source_motor",
                                flatpanel_motor="flatpanel_motor",
                                setups="xray_setup",
                            ),
                        ),
                        (
                            "Script Status",
                            panel(
                                "nicos_ess.gui.panels.status.ScriptStatusPanel",
                                eta=True,
                            ),
                        ),
                    ),
                ),  # vsplit
                panel(
                    "nicos_ess.gui.panels.devices.DevicesPanel",
                    dockpos="right",
                ),
            ),  # hsplit
        ),
        (
            "Scripting",
            panel("nicos_ess.gui.panels.remote_editor.EditorPanel", tools=None),
        ),
        (
            "History",
            panel("nicos_ess.gui.panels.history.HistoryPanel"),
        ),
        (
            "History(TESTING)",
            panel("nicos_ess.gui.panels.history_pyqt.HistoryPanel"),
        ),
        (
            "Logs",
            tabbed(
                ("Errors", panel("nicos_ess.gui.panels.errors.ErrorPanel")),
                ("Log files", panel("nicos_ess.gui.panels.logviewer.LogViewerPanel")),
            ),
        ),
        position="left",
        margins=(25, 10, 25, 35),
        textpadding=(60, 20),
        icons={
            "Experiment": ":/material/science",
            "Samples": ":/material/inventory",
            "Setup": ":/material/widgets",
            "Instrument interaction": ":/material/precision_manufacturing",
            "Scripting": ":/material/code",
            "History": ":/material/query_stats",
            "Logs": ":/material/manage_search",
        },
    ),  # tabbed
)  # docked

windows = []

options = {
    "mainwindow_class": "nicos_ess.gui.mainwindow.MainWindow",
}
