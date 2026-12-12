import xml.etree.ElementTree as ET

import pytest

from batchstack.networktools.sipp_docker import BUNDLED_SCENARIO_DIR

SCENARIOS = sorted(BUNDLED_SCENARIO_DIR.glob("*.xml"))


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.name)
def test_bundled_scenario_is_well_formed(path):
    root = ET.parse(path).getroot()
    assert root.tag == "scenario"


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.name)
def test_retrans_is_sane(path):
    # retrans is milliseconds; RFC 3261 T1 is 500ms (regression: options.xml had retrans="3")
    for send in ET.parse(path).getroot().iter("send"):
        if "retrans" in send.attrib:
            assert int(send.attrib["retrans"]) >= 500


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda p: p.name)
def test_requests_have_max_forwards(path):
    for send in ET.parse(path).getroot().iter("send"):
        first = (send.text or "").strip().splitlines()[0:1]
        if first and not first[0].startswith("SIP/2.0"):  # a request, not a response
            assert "Max-Forwards:" in send.text
