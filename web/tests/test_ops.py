"""The owner's one-time Google Cloud files (web/ops/, web/docs/USAGE.md) agree with the code."""

import json
import re
from itertools import combinations
from pathlib import Path

from accuratum_web.usage import EVENTS

ROOT = Path(__file__).parents[2]
OPS = ROOT / "web" / "ops"
METRIC = json.loads((OPS / "usage-metric.json").read_text(encoding="utf-8"))
DASHBOARD = json.loads((OPS / "usage-dashboard.json").read_text(encoding="utf-8"))
METRIC_TYPE = f"logging.googleapis.com/user/{METRIC['name']}"
FIELDS = {"event"} | {field for fields in EVENTS.values() for field in fields}


def _widgets():
    return [tile["widget"] for tile in DASHBOARD["mosaicLayout"]["tiles"]]


def _queries():
    for widget in _widgets():
        if "xyChart" in widget:
            yield from (data["timeSeriesQuery"]["timeSeriesFilter"] for data in widget["xyChart"]["dataSets"])
        elif "scorecard" in widget:
            yield widget["scorecard"]["timeSeriesQuery"]["timeSeriesFilter"]


def test_the_metric_counts_every_event_of_the_deployed_service():
    deploy = (ROOT / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")
    service = re.search(r"^\s+SERVICE: (\S+)$", deploy, re.M).group(1)
    assert f'resource.labels.service_name="{service}"' in METRIC["filter"]
    assert set(re.findall(r'"(\w+)"', METRIC["filter"].split("jsonPayload.event=")[1])) == set(EVENTS)


def test_the_metric_has_a_label_for_every_logged_field():
    labels = {label["key"] for label in METRIC["metricDescriptor"]["labels"]}
    assert labels == FIELDS == set(METRIC["labelExtractors"])
    assert all(METRIC["labelExtractors"][k] == f"EXTRACT(jsonPayload.{k})" for k in labels)
    assert (METRIC["metricDescriptor"]["metricKind"], METRIC["metricDescriptor"]["valueType"]) == ("DELTA", "INT64")


def test_every_chart_reads_a_known_event_and_its_own_fields():
    queries = list(_queries())
    assert len(queries) >= len(EVENTS)
    for query in queries:
        assert f'metric.type="{METRIC_TYPE}"' in query["filter"]
        (event,) = re.findall(r'metric\.label\.event="(\w+)"', query["filter"])
        assert event in EVENTS
        for field in query["aggregation"]["groupByFields"]:
            assert field.removeprefix("metric.label.") in EVENTS[event], (event, field)
    assert {re.search(r'event="(\w+)"', q["filter"]).group(1) for q in queries} == set(EVENTS)


def test_the_tiles_fit_the_grid_without_overlapping():
    columns = DASHBOARD["mosaicLayout"]["columns"]
    tiles = DASHBOARD["mosaicLayout"]["tiles"]
    assert all(t["xPos"] + t["width"] <= columns for t in tiles)
    for a, b in combinations(tiles, 2):
        apart_x = a["xPos"] + a["width"] <= b["xPos"] or b["xPos"] + b["width"] <= a["xPos"]
        apart_y = a["yPos"] + a["height"] <= b["yPos"] or b["yPos"] + b["height"] <= a["yPos"]
        assert apart_x or apart_y, (a["widget"]["title"], b["widget"]["title"])


def test_the_usage_doc_creates_both_from_these_files():
    doc = (ROOT / "web" / "docs" / "USAGE.md").read_text(encoding="utf-8")
    assert f"gcloud logging metrics create {METRIC['name']}" in doc
    assert "--config-from-file=web/ops/usage-metric.json" in doc
    assert "--config-from-file=web/ops/usage-dashboard.json" in doc
    assert "https://pypistats.org/packages/accuratum" in doc
