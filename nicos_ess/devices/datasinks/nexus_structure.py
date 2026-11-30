"""Build File Writer NeXus JSON from templates and NICOS metadata."""

import copy
import json
from collections import defaultdict

from nicos import session
from nicos.core import (
    ConfigurationError,
    Device,
    NicosError,
    Override,
    Param,
    oneof,
    relative_path,
)
from nicos.core.device import DeviceAlias
from nicos_ess.devices.datasinks.portable_nexus_group import PortableNexusGroup
from nicos_ess.devices.datasinks.scan_log import ScanLogSink
from nicos_ess.devices.mixins import HasNexusConfig
from nicos_ess.nexus.converter import NexusTemplateConverter
from nicos_ess.utilities.json_utils import (
    append_group_under,
    build_json,
    build_named_index_map,
    generate_dataset_json,
    generate_group_json,
    generate_nxlog_json,
    get_by_named_path,
)

ALLOWED_INSTRUMENT_NAMES = [
    "",  # Empty string is necessary for non-instrument instances
    "beer",
    "bifrost",
    "dream",
    "estia",
    "freia",
    "loki",
    "magic",
    "nmx",
    "odin",
    "skadi",
    "tbl",
    "ymir",
]

# Groups of these NeXus classes describe a physical component and need a
# depends_on, which is "." when no transformation places them.
PHYSICAL_COMPONENTS = {
    "NXaperture",
    "NXattenuator",
    "NXbeam",
    "NXbeam_stop",
    "NXbending_magnet",
    "NXcapillary",
    "NXcollimator",
    "NXcrystal",
    "NXdetector",
    "NXdetector_module",
    "NXdisk_chopper",
    "NXfermi_chopper",
    "NXfilter",
    "NXflipper",
    "NXfresnel_zone_plate",
    "NXgrating",
    "NXguide",
    "NXinsertion_device",
    "NXmirror",
    "NXmoderator",
    "NXmonitor",
    "NXmonochromator",
    "NXpinhole",
    "NXpolarizer",
    "NXpositioner",
    "NXsample",
    "NXsensor",
    "NXslit",
    "NXsource",
    "NXvelocity_selector",
    "NXxraylens",
}


def _node_name(node):
    return node.get("name") or node.get("config", {}).get("name")


def _has_child(group, name):
    return any(_node_name(child) == name for child in group["children"])


def _add_unless_present(group, node, group_path, log, where):
    """Append node to the group, unless the group has an entry of its name."""
    if _has_child(group, _node_name(node)):
        log.warning(
            "'%s/%s' is already %s, not adding it again",
            group_path,
            _node_name(node),
            where,
        )
    else:
        group["children"].append(node)


def _nx_class(node):
    for attr in node.get("attributes", []):
        if attr.get("name") == "NX_class":
            return attr.get("values")


class NexusStructureProvider(Device):
    """Interface for devices that provide a File Writer NeXus structure."""

    parameter_overrides = {
        "visibility": Override(default=()),
    }

    def get_structure(self, metainfo, counter):
        raise NotImplementedError("must implement get_structure method")


class NexusStructureJsonFile(NexusStructureProvider):
    """Build a run-specific NeXus structure from a JSON template.

    The template is filtered for the loaded setups and active structure alias,
    then extended with the devices' nexus_config groups, proposal metadata,
    users, sample details and detector array sizes.
    """

    parameters = {
        "nexus_config_path": Param(
            "NeXus configuration filepath",
            type=relative_path,
            mandatory=True,
            userparam=True,
            settable=True,
        ),
        "area_det_collector_device": Param(
            "Area collector device name",
            type=str,
            mandatory=False,
            userparam=True,
            settable=True,
        ),
        "instrument_name": Param(
            "Instrument name",
            type=oneof(*ALLOWED_INSTRUMENT_NAMES),
            mandatory=True,
            userparam=True,
            settable=False,
        ),
    }

    _path_map = None

    def get_structure(self, metainfo, counter):
        structure = self._load_structure()
        structure = self._insert_extra_devices(structure)
        structure = self._filter_structure(structure)
        structure = self._insert_metadata(structure, metainfo, counter)
        structure = self._insert_array_size(structure)
        return json.dumps(structure)

    def _load_structure(self):
        with open(self.nexus_config_path, encoding="utf-8") as file:
            structure = file.read()
        json_struct = json.loads(structure)
        # Build the initial name→index map (groups only)
        self._path_map = build_named_index_map(json_struct, include_datasets=False)
        return json_struct

    def _refresh_map(self, structure):
        """Rebuild the name→index map after structural mutations."""
        self._path_map = build_named_index_map(structure, include_datasets=False)

    def _get_node(self, structure, named_path, *, refresh_on_miss=True):
        """Fetch a node via named path using the current map. Optionally refresh map on miss."""
        try:
            return get_by_named_path(structure, self._path_map, named_path)  # type: ignore[arg-type]
        except KeyError:
            if refresh_on_miss:
                self._refresh_map(structure)
                return get_by_named_path(structure, self._path_map, named_path)  # type: ignore[arg-type]
            raise

    def _check_for_device(self, name):
        try:
            return session.getDevice(name)
        except ConfigurationError:
            return None

    def _filter_structure(self, structure):
        loaded_devices = [str(dev) for dev in session.devices]
        nexus_alias = session.getDevice("NexusStructure").alias

        self._filter_items(structure, self._are_required_devices_loaded, loaded_devices)
        self._filter_items(structure, self._is_nexus_alias_correct, nexus_alias)
        if device := self._check_for_device("component_tracking_ODIN"):
            self._filter_items(
                structure, self._is_tracking_valid, device.valid_components
            )
        self._refresh_map(structure)
        return structure

    def _filter_items(self, data, condition_func, condition_arg):
        data["children"] = [
            item for item in data["children"] if condition_func(item, condition_arg)
        ]

        for item in data["children"]:
            if "children" in item:
                self._filter_items(item, condition_func, condition_arg)

    def _are_required_devices_loaded(self, item, loaded_devices):
        if not isinstance(item, dict) or "required_devices" not in item:
            return True

        return all(dev in loaded_devices for dev in item["required_devices"])

    def _is_nexus_alias_correct(self, item, nexus_alias):
        if not isinstance(item, dict) or not item.get("required_nexus"):
            return True

        return item["required_nexus"] == nexus_alias

    def _is_tracking_valid(self, item, valid_tracking):
        if not isinstance(item, dict) or not item.get("required_tracking"):
            return True
        return item["required_tracking"] in valid_tracking

    def _insert_metadata(self, structure, metainfo, counter):
        datasets = [
            self._create_dataset("title", metainfo[("Exp", "run_title")][0]),
            # TODO: rename `experiment_identifier` to `proposal_id`
            # Despite its name, this holds the parent proposal id (123456).
            self._create_dataset(
                "experiment_identifier", metainfo[("Exp", "proposal")][0]
            ),
            self._create_dataset(
                "experiment_id", metainfo.get(("Exp", "experiment"), [""])[0]
            ),
            self._create_dataset(
                "experiment_description", metainfo[("Exp", "title")][0]
            ),
            self._create_dataset("scripts", metainfo[("Exp", "scripts")][0]),
            self._create_dataset("entry_identifier", str(counter)),
            self._create_dataset("entry_identifier_uuid", metainfo[("Exp", "job_id")]),
        ]
        entry_group = self._get_node(structure, "/entry")
        entry_group["children"].extend(datasets)
        entry_group["children"].append(self._create_mdat())

        self._refresh_map(structure)

        structure = self._insert_users(structure, metainfo)
        structure = self._insert_samples(structure, metainfo)
        return structure

    def _insert_extra_devices(self, structure):
        self._insert_portable_groups(structure)
        by_path = self._nexus_config_groups()
        if tracker := self._check_for_device("component_tracking"):
            groups = build_json(tracker._generate_json_configs_groups())
            by_path["/entry/instrument"]["component_tracker"] = generate_group_json(
                "component_tracker", "NXcollection", groups
            )
        for sink in session.datasinks:
            if isinstance(sink, ScanLogSink):
                by_path["/entry"]["scan_log"] = generate_group_json(
                    "scan_log", "NXcollection", sink.nexus_logs()
                )

        for path, groups in sorted(by_path.items()):
            for name, node in groups.items():
                group_path = f"{path}/{name}"
                if group_path in self._path_map:
                    existing = self._get_node(structure, group_path)
                    for child in node["children"]:
                        _add_unless_present(
                            existing,
                            child,
                            group_path,
                            self.log,
                            "in the NeXus template",
                        )
                    continue
                if _nx_class(node) in PHYSICAL_COMPONENTS and not _has_child(
                    node, "depends_on"
                ):
                    node["children"].append(
                        generate_dataset_json("depends_on", ".", "")
                    )
                try:
                    _, self._path_map = append_group_under(
                        structure, self._path_map, path, node, refresh_map=True
                    )
                except KeyError:
                    self.log.warning(
                        "NeXus path '%s' not found in template; skipping.", path
                    )
        return structure

    def _insert_portable_groups(self, structure):
        for dev in session.devices.values():
            if not isinstance(dev, PortableNexusGroup):
                continue
            node = dev.get_nexus_group()
            group_path = f"/entry/instrument/{node['name']}"
            if group_path in self._path_map:
                raise ConfigurationError(
                    self, f"{dev}: '{group_path}' is already in the NeXus template"
                )
            _, self._path_map = append_group_under(
                structure, self._path_map, "/entry/instrument", node, refresh_map=True
            )

    def _nexus_config_groups(self):
        """Build {nexus_path: {group_name: group node}} from all nexus_configs."""
        by_path = defaultdict(dict)
        for dev in session.devices.values():
            # An alias has the nexus_config of the device it points to.
            if isinstance(dev, DeviceAlias) or not isinstance(dev, HasNexusConfig):
                continue
            for cfg in dev.nexus_config:
                path = cfg.get("nexus_path", "/entry/instrument")
                group = by_path[path].setdefault(
                    cfg["group_name"],
                    generate_group_json(cfg["group_name"], cfg["nx_class"], []),
                )
                _add_unless_present(
                    group,
                    self._nexus_config_node(dev, cfg),
                    f"{path}/{cfg['group_name']}",
                    dev.log,
                    "written by another nexus_config",
                )
        return by_path

    def _nexus_config_node(self, dev, cfg):
        name = cfg.get("name") or "_".join(filter(None, (dev.name, cfg.get("suffix"))))
        units = cfg.get("units", "")
        if cfg["dataset_type"] == "static_read":
            return generate_dataset_json(name, dev.read(0), units)
        elif cfg["dataset_type"] == "static_value":
            return generate_dataset_json(name, cfg["value"], units)
        elif "source_name" in cfg:
            return generate_nxlog_json(
                name, cfg["schema"], cfg["source_name"], cfg["topic"], units
            )
        if isinstance(session.cache.get(dev, "value"), str):
            self.log.warning(
                "%s has a string value, which the NICOS collector does not "
                "forward; its NXlog will be empty",
                dev,
            )
        topic = f"{session.instrument.name.lower()}_nicos_devices"
        return generate_nxlog_json(name, "f144", dev.name.lower(), topic, units)

    def _insert_array_size(self, structure):
        dumped_structure = json.dumps(structure)
        if "$AREADET$" not in dumped_structure:
            return structure

        if not self.area_det_collector_device:
            raise ConfigurationError(
                "Area detector collector device not "
                "set for structure with area detector"
            )

        self._replace_area_detector_placeholder(structure)
        return structure

    def _replace_area_detector_placeholder(self, data):
        for item in data["children"]:
            if item.get("config", {}).get("array_size") == "$AREADET$":
                item["config"]["array_size"] = []
                for val in self._get_detector_device_array_size(item["config"]):
                    item["config"]["array_size"].append(val)
            if "children" in item:
                self._replace_area_detector_placeholder(item)

    def _get_detector_device_array_size(self, json_config):
        area_detector_collector = session.getDevice(self.area_det_collector_device)
        return area_detector_collector.get_array_size(
            json_config["topic"], json_config["source"]
        )

    def _generate_nxclass_template(self, nx_class, prefix, entities, skip_keys=None):
        temp = []
        for entity in entities:
            entity_name = entity.get("name", "").replace(" ", "")
            if not entity_name:
                continue

            result = {
                "type": "group",
                "name": f"{prefix}_{entity_name}",
                "attributes": {"NX_class": nx_class},
                "children": [],
            }
            for n, v in entity.items():
                if skip_keys and n in skip_keys:
                    continue
                result["children"].append(
                    {
                        "module": "dataset",
                        "config": {"name": n, "values": v, "dtype": "string"},
                    }
                )
            temp.append(result)
        return temp

    def _generate_samples_group_list(self, entities, skip_keys=None):
        children = []
        if entities:
            for n, v in entities.items():
                if skip_keys and n in skip_keys:
                    continue
                children.append(
                    {
                        "module": "dataset",
                        "config": {"name": n, "values": v, "dtype": "string"},
                    }
                )
        return children

    def _generate_samples_link_list(self, entities):
        children = []
        if entities:
            for n, p in entities.items():
                children.append(
                    {
                        "module": "link",
                        "config": {"name": n, "type": "NXlink", "source": p},
                    }
                )
        return children

    def _insert_samples(self, structure, metainfo):
        all_samples = metainfo.get(("Sample", "samples"))
        if not all_samples:
            return structure

        instrument = self._get_instrument_name(structure)
        if instrument == "LOKI" and ("sample_changer", "value") in metainfo:
            sample_name = self._get_sample_name_from_sample_changer(
                all_samples, metainfo
            )
        else:
            sample_name = metainfo.get(("Sample", "samplename"), [None])[0]
        if sample_name in [None, ""]:
            self.log.error("Error! Did you forget to set a sample?")

        sample_info = self._get_sample_info(all_samples, sample_name)
        samples_list = self._generate_samples_group_list(
            sample_info, skip_keys=["number_of"]
        )

        nxinstrument_structure = None
        try:
            nxinstrument_structure = self._get_node(
                structure, "/entry/instrument", refresh_on_miss=False
            )
        except KeyError:
            nxinstrument_structure = self._find_nxinstrument(structure)

        link_info = {
            "temperature": metainfo.get(("Sample", "temperature")),
            "electric_field": metainfo.get(("Sample", "electric_field")),
            "magnetic_field": metainfo.get(("Sample", "magnetic_field")),
        }
        for field_name, field_metainfo in link_info.items():
            if not field_metainfo:
                continue
            value = field_metainfo[0]
            dev_path = self._find_device_path(nxinstrument_structure, value)

            if not dev_path:
                self.log.debug(
                    f"Sample field '{field_name}' cannot be linked to device "
                    f"'{value}' since device is not in structure. Skipping."
                )
                continue

            field_dict = (
                {field_name: f"/entry/{'/'.join(dev_path)}"}
                if dev_path
                else {field_name: value}
            )

            samples_list.extend(self._generate_samples_link_list(field_dict))

        if not samples_list:
            return structure

        entry_group = self._get_node(structure, "/entry")
        for child in entry_group.get("children", []):
            if not isinstance(child, dict) or "attributes" not in child:
                continue

            if any(
                attr.get("name") == "NX_class" and attr.get("values") == "NXsample"
                for attr in child["attributes"]
            ):
                children = child.setdefault("children", [])
                taken = {_node_name(c) for c in children}
                for node in samples_list:
                    if _node_name(node) in taken:
                        self.log.warning(
                            "sample field '%s' is not written, the NeXus sample "
                            "group already has an entry of that name",
                            _node_name(node),
                        )
                        continue
                    children.append(node)
                self._refresh_map(structure)
                return structure

        self.log.warning(
            "Could not find the NXsample group in the NeXus JSON structure"
        )
        return structure

    def _get_sample_name_from_sample_changer(self, samples, metainfo):
        current_position = metainfo.get(("sample_changer", "value"))[0]
        for sample in samples[0].values():
            if sample["position"] == current_position:
                return sample["name"]
        else:
            return None

    def _get_sample_info(self, samples, sample_name):
        sample_info = None
        for sample in samples[0].values():
            if sample["name"] == sample_name:
                sample_info = sample.copy()
                break
        if sample_info and "position" in sample_info:
            del sample_info["position"]
        return sample_info

    def _get_instrument_name(self, structure):
        mapping = build_named_index_map(structure)
        try:
            node = get_by_named_path(structure, mapping, "/entry/instrument/name")
            return node["config"]["values"]
        except KeyError:
            return "UNKNOWN"

    def _find_nxinstrument(self, structure):
        try:
            return self._get_node(structure, "/entry/instrument", refresh_on_miss=False)
        except KeyError:
            pass

        # Fallback: scan children of /entry
        try:
            entry_group = self._get_node(structure, "/entry")
        except KeyError:
            return None

        for child in entry_group.get("children", []):
            if not isinstance(child, dict) or "attributes" not in child:
                continue

            if any(
                attr.get("name") == "NX_class" and attr.get("values") == "NXinstrument"
                for attr in child["attributes"]
            ):
                return child

        return None

    def _find_device_path(self, structure, dev_name):
        def search_node(node, path):
            if isinstance(node, dict):
                if node.get("name") == dev_name:
                    return path + [node["name"]]
                if "children" in node:
                    for child in node["children"]:
                        try:
                            found_path = search_node(child, path + [node["name"]])
                        except Exception as e:
                            self.log.error(
                                "Failed!  Error %s at the following node %s", e, node
                            )
                            raise e
                        if found_path:
                            return found_path
            return None

        return search_node(structure, [])

    def _insert_users(self, structure, metainfo):
        users = self._generate_nxclass_template(
            "NXuser",
            "user",
            metainfo[("Exp", "users")][0],
        )
        if users:
            entry_group = self._get_node(structure, "/entry")
            entry_group["children"].extend(users)
            self._refresh_map(structure)
        return structure

    def _create_dataset(self, name, values):
        return {
            "module": "dataset",
            "config": {"name": name, "values": values, "type": "string"},
        }

    def _create_mdat(self):
        return {
            "module": "mdat",
            "config": {"items": ["start_time", "end_time"]},
        }


class NexusStructureTemplate(NexusStructureProvider):
    parameters = {
        "templatesmodule": Param(
            "Python module containing NeXus nexus_templates", type=str, mandatory=True
        ),
        "templatename": Param(
            "Template name from the nexus_templates module", type=str, mandatory=True
        ),
    }

    _templates = []
    _template = None

    def doInit(self, mode):
        self.log.info(self.templatesmodule)
        self._templates = __import__(self.templatesmodule, fromlist=[self.templatename])
        self.log.info("Finished importing nexus_templates")
        self.set_template(self.templatename)

    def set_template(self, val):
        """
        Sets the template from the given template modules.
        Parses the template using *parserclass* method parse. The parsed
        root, event kafka streams and device placeholders are then set.
        :param val: template name
        """
        if not hasattr(self._templates, val):
            raise NicosError(
                f"Template {val} not found in module {self.templatesmodule}"
            )

        self._template = getattr(self._templates, val)

        if self.templatename != val:
            self._setROParam("templatename", val)

    def get_structure(self, metainfo, counter):
        template = copy.deepcopy(self._template)
        converter = NexusTemplateConverter()
        structure = converter.convert(template, metainfo)
        return json.dumps(structure)
