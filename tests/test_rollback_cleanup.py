# Copyright 2026 The Krkn Authors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from krkn_lib.telemetry.ocp import KrknTelemetryOpenshift

from krkn.rollback.config import RollbackConfig, RollbackContent
from krkn.rollback.handler import set_rollback_context_decorator
from krkn.scenario_plugins.abstract_scenario_plugin import AbstractScenarioPlugin


def rollback_broken(rollback_content: RollbackContent, lib_telemetry: KrknTelemetryOpenshift):
    raise RuntimeError("cluster not reachable")


class FakePlugin(AbstractScenarioPlugin):
    """Scenario "a" fails, scenario "b" passes. "b" registers two rollback files."""

    @set_rollback_context_decorator
    def run(self, run_uuid, scenario, lib_telemetry, scenario_telemetry):
        passes = scenario.endswith("b")
        for _ in range(2 if passes else 1):
            self.rollback_handler.set_rollback_callable(
                rollback_broken, RollbackContent(resource_identifier=scenario)
            )
        return 0 if passes else 1

    def get_scenario_types(self):
        return ["fake_scenarios"]


@patch("krkn.scenario_plugins.abstract_scenario_plugin.cerberus")
@patch("krkn.scenario_plugins.abstract_scenario_plugin.utils")
class TestRollbackCleanupOwnership(unittest.TestCase):

    def setUp(self):
        config = RollbackConfig()
        previous = (config._auto, config._versions_directory)
        self.addCleanup(lambda: (setattr(config, "_auto", previous[0]),
                                 setattr(config, "_versions_directory", previous[1])))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        config._versions_directory = os.path.join(tmp.name, "rollback")
        self.scenarios = [os.path.join(tmp.name, name) for name in ("a", "b")]
        for scenario in self.scenarios:
            open(scenario, "w").close()

    def _run(self, auto):
        RollbackConfig()._auto = auto
        FakePlugin("fake_scenarios").run_scenarios(
            "uuid1",
            self.scenarios,
            {"tunings": {"wait_duration": 0}, "telemetry": {"events_backup": False}},
            MagicMock(),
        )
        return RollbackConfig.search_rollback_version_files("uuid1", "fake_scenarios")

    def _assert_only_file_of_a_is_left(self, files):
        self.assertEqual(len(files), 1)
        with open(files[0]) as version_file:
            content = version_file.read()
        self.assertIn(f'resource_identifier="{self.scenarios[0]}"', content)

    def test_success_keeps_file_of_earlier_failed_rollback(self, *_):
        self._assert_only_file_of_a_is_left(self._run(auto=True))

    def test_success_keeps_file_when_auto_rollback_is_off(self, *_):
        self._assert_only_file_of_a_is_left(self._run(auto=False))


if __name__ == "__main__":
    unittest.main()
