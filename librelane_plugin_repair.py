"""
LibreLane plugin: the project's changes to placement and repair after clock tree
synthesis.

LibreLane loads this file automatically, like librelane_plugin_sram_pdn.py. The
"meta" block in src/config.json puts these steps in place of the standard ones
and adds a second repair pass before detailed routing. Each step runs LibreLane's
own script with one line replaced by a file in flow/:

- flow/dpl.tcl uses OpenROAD's diamond search legalizer, and spreads the new hold
  buffers once after clock tree synthesis.
- flow/antenna.tcl keeps placed cells where they are while diodes are inserted.
- flow/sram_input_buffers.tcl puts a buffer beside SRAM inputs that have a weak or
  distant driver. Only the second pass uses it.
- flow/route_antennas.tcl repairs antennas after detailed routing without giving
  the repaired nets a new route plan.

The first pass uses the PDK's wire estimates. The second uses wire resistance and
capacitance fitted to an extracted layout, with small margins. Fitted values from
the start added so many cells that the design did not route.
"""
import os
from decimal import Decimal

from librelane.steps import Step
from librelane.steps import openroad
from librelane.steps.openroad import (
    CheckAntennas,
    DetailedRouting as StandardDetailedRouting,
    RepairAntennas as StandardRepairAntennas,
    RepairDesignPostGRT as StandardRepairDesignPostGRT,
    ResizerTimingPostCTS as StandardTimingPostCTS,
    ResizerTimingPostGRT as StandardTimingPostGRT,
)

FLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "flow")
LEGALIZE = "source $::env(SCRIPTS_DIR)/openroad/common/dpl.tcl"
ANTENNAS = "log_cmd repair_antennas {*}$arg_list"


def source(*names):
    return "\n".join(f"source {{{os.path.join(FLOW, name)}}}" for name in names)


class _Patched:
    """Writes a copy of the standard script with one line replaced."""

    line = LEGALIZE
    files = ("dpl.tcl",)

    def get_script_path(self):
        original = super().get_script_path()
        with open(original, encoding="utf8") as f:
            text = f.read()
        if text.count(self.line) != 1:
            raise RuntimeError(f"{original}: expected one line '{self.line}'. The LibreLane version may have changed.")
        path = os.path.join(os.path.abspath(self.step_dir), "project_" + os.path.basename(original))
        with open(path, "w", encoding="utf8") as f:
            f.write(text.replace(self.line, source(*self.files)))
        return path


@Step.factory.register()
class ResizerTimingPostCTS(_Patched, StandardTimingPostCTS):
    id = "Project.ResizerTimingPostCTS"


@Step.factory.register()
class RepairDesignPostGRT(_Patched, StandardRepairDesignPostGRT):
    id = "Project.RepairDesignPostGRT"


class _DiodeInsertion(_Patched, openroad._DiodeInsertion):
    id = "Project.DiodeInsertion"
    line = ANTENNAS
    files = ("antenna.tcl",)


@Step.factory.register()
class RepairAntennas(StandardRepairAntennas):
    id = "Project.RepairAntennas"
    Steps = [_DiodeInsertion, CheckAntennas]


@Step.factory.register()
class ResizerTimingPostGRT(_Patched, StandardTimingPostGRT):
    id = "Project.ResizerTimingPostGRT"


# Second pass. Resistance in kohm/um and capacitance in pF/um.
FITTED_WIRES = {
    "*": {
        layer: {"res": Decimal(res), "cap": Decimal(cap)}
        for layer, res, cap in (
            ("Metal1", "0.000844", "0.0002"),
            ("Metal2", "0.000515", "0.00018"),
            ("Metal3", "0.000515", "0.000225"),
            ("Metal4", "0.000515", "0.00019"),
        )
    }
}


class _FinalPass:
    def __init__(self, config, *args, **kwargs):
        config = config.copy(
            LAYERS_RC=FITTED_WIRES,
            GRT_DESIGN_REPAIR_MAX_SLEW_PCT=Decimal(15),
            GRT_DESIGN_REPAIR_MAX_CAP_PCT=Decimal(15),
            GRT_DESIGN_REPAIR_MAX_WIRE_LENGTH=Decimal(800),
            GRT_ANTENNA_REPAIR_MARGIN=15,
            GRT_ANTENNA_REPAIR_ITERS=8,
        )
        super().__init__(config, *args, **kwargs)


@Step.factory.register()
class FinalRepairDesign(_FinalPass, RepairDesignPostGRT):
    id = "Project.FinalRepairDesign"
    files = ("sram_input_buffers.tcl", "dpl.tcl")


@Step.factory.register()
class FinalRepairAntennas(_FinalPass, RepairAntennas):
    id = "Project.FinalRepairAntennas"


@Step.factory.register()
class FinalTiming(_FinalPass, ResizerTimingPostGRT):
    id = "Project.FinalTiming"


@Step.factory.register()
class DetailedRouting(_Patched, StandardDetailedRouting):
    id = "Project.DetailedRouting"
    line = "set i 0"
    files = ("route_antennas.tcl", "corridors.tcl")

    def get_script_path(self):
        path = super().get_script_path()
        with open(path, encoding="utf8") as f:
            text = f.read()
        old = "set diodes_inserted [log_cmd repair_antennas {*}$arg_list]"
        if text.count(old) != 1:
            raise RuntimeError("LibreLane antenna loop changed")
        text = text.replace(source(*self.files), source(*self.files) + "\nset i 0")
        with open(path, "w", encoding="utf8") as f:
            f.write(text.replace(old, "set diodes_inserted [ant_round $i $arg_list]"))
        return path
